# -*- coding: utf-8 -*-
"""mct_v2 detektör katmanı: ad-görsel eşleşme, görsel kalite ve Türkçe yazım/encoding."""
from __future__ import annotations

import difflib
import io
import os
import re
from dataclasses import dataclass
from typing import Iterable, List, Optional, Tuple
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from . import net
from .config import GENERIC_ICON_WORDS, S, TR_SUFFIXES, TYPO_MAP
from .core import Deadline

try:
    from PIL import Image, ImageFilter, ImageStat
except Exception:  # pragma: no cover
    Image = None
    ImageFilter = None
    ImageStat = None

_URL_OR_EMAIL_RX = re.compile(r"(https?://\S+|www\.\S+|\S+@\S+\.\S+)", re.I)
_HEX_OR_CODE_RX = re.compile(r"\b(?:[0-9a-f]{7,}|[A-Z0-9_-]{12,})\b")
_MOJIBAKE_RX = re.compile(r"(?:\ufffd|[ÃÄÅ][A-Za-z0-9]|â€[™œžš•]|Ã§|Ã¶|Ã¼|Ä±|Ä°|ÅŸ|Å)")
_DOUBLE_SPACE_RX = re.compile(r" {2,}")
_SPACE_BEFORE_PUNCT_RX = re.compile(r"\s+[.,!?;:](?:\s|$)")
_REPEAT_WORD_RX = re.compile(r"\b([a-zçğıöşü]{2,})\s+\1\b", re.I)
_WORD_RX = re.compile(r"[a-zçğıöşü]+", re.I)

_SUFFIX_PATTERN = re.compile(
    r"(?:" + "|".join(re.escape(s) for s in TR_SUFFIXES) + r")$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class DetectionResult:
    matched: bool
    category: str
    detail: str
    weight: int
    confidence: float
    meta: dict


def normalize_stem(text: str) -> str:
    cleaned = re.sub(r"\.[a-z0-9]{2,5}$", "", (text or "").lower())
    cleaned = re.sub(r"[-_]+", " ", cleaned)
    cleaned = re.sub(r"\b[0-9a-f]{8,}\b", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def compact_alnum(text: str) -> str:
    return re.sub(r"[^a-z0-9çğıöşü]+", "", normalize_stem(text))


def extract_numbers(text: str) -> List[str]:
    return re.findall(r"\d+", (text or "").lower())


def extract_tokens(text: str) -> set[str]:
    words = _WORD_RX.findall(normalize_stem(text))
    return {w.lower() for w in words if len(w) > 2 and w.lower() not in GENERIC_ICON_WORDS}


def strip_tr_suffix(word: str) -> str:
    low = (word or "").lower()
    if len(low) <= 4:
        return low
    stem = _SUFFIX_PATTERN.sub("", low)
    return stem if len(stem) >= 3 else low


def is_suspicious_title(title: str) -> bool:
    t = (title or "").strip()
    if not t or len(t) < 2 or re.fullmatch(r"[\d\W_]+", t):
        return True
    low = t.lower()
    return any(k in low for k in ("undefined", "null", "nan", "lorem", "test title"))


def _is_icon_like_path(img_url: str) -> bool:
    path = (urlparse(img_url or "").path or "").lower()
    if path.endswith(".svg"):
        return True
    stem = os.path.basename(path)
    toks = {w for w in re.findall(r"[a-z0-9]+", stem) if len(w) > 1}
    return bool(toks) and toks.issubset(GENERIC_ICON_WORDS)


def check_title_image_mismatch(title: str, img_url: str, img_alt: str = "") -> DetectionResult:
    """Oyun başlığı ile görsel dosyası/alt metni arasındaki uyumsuzlukları güven skoruyla döndürür."""
    if _is_icon_like_path(img_url):
        return DetectionResult(False, "", "", 0, 0.0, {"reason": "icon_asset"})

    file_name = os.path.basename(urlparse(img_url or "").path)
    file_toks = extract_tokens(file_name)
    title_toks = extract_tokens(title)
    title_nums = extract_numbers(title)
    img_nums = extract_numbers(f"{file_name} {img_alt}")

    if ("'" in (img_alt or "") or "’" in (img_alt or "")) and ("'" not in title and "’" not in title):
        alt_comp = compact_alnum(img_alt)
        t_comp = compact_alnum(title)
        ratio = difflib.SequenceMatcher(None, alt_comp, t_comp).ratio() if (alt_comp and t_comp) else 0.0
        if ratio >= 0.8:
            return DetectionResult(
                True,
                "İsim Yazımı / Kesme İşareti Farkı (×8)",
                f"'{title}' ile '{img_alt}' yazım farkı taşıyor.",
                8,
                round(ratio, 2),
                {"file_name": file_name},
            )

    t_comp, f_comp = compact_alnum(title), compact_alnum(file_name)
    if len(t_comp) >= 3 and len(f_comp) >= 3:
        if t_comp != f_comp and (
            t_comp.startswith(f_comp)
            or f_comp.startswith(t_comp)
            or t_comp in f_comp
            or f_comp in t_comp
        ):
            diff_part = f_comp.replace(t_comp, "", 1) if t_comp in f_comp else t_comp.replace(f_comp, "", 1)
            ratio = difflib.SequenceMatcher(None, t_comp, f_comp).ratio()
            return DetectionResult(
                True,
                "Sonek / Versiyon Uyuşmazlığı (×8)",
                f"'{title}' ile '{file_name}' kök farkı: '{diff_part or '?'}'.",
                8,
                round(max(0.7, ratio), 2),
                {"file_name": file_name, "diff": diff_part},
            )

    if title_nums and img_nums and title_nums != img_nums:
        return DetectionResult(
            True,
            "Versiyon / Sayı Uyuşmazlığı (×8)",
            f"'{title}' ({','.join(title_nums)}) != '{file_name}' ({','.join(img_nums)})",
            8,
            0.9,
            {"title_nums": title_nums, "img_nums": img_nums},
        )

    if len(t_comp) >= 4 and len(f_comp) >= 3:
        ratio = difflib.SequenceMatcher(None, t_comp, f_comp).ratio()
        if (t_comp in f_comp or f_comp in t_comp) and t_comp != f_comp and ratio < 0.96:
            return DetectionResult(
                True,
                "Ad-Görsel Eksik/Fazla Karakter (×8)",
                f"'{title}' ile '{file_name}' birebir aynı değil.",
                8,
                round(ratio, 2),
                {"file_name": file_name},
            )

    if file_toks and not file_toks.issubset(GENERIC_ICON_WORDS) and title_toks and not (title_toks & file_toks):
        return DetectionResult(
            True,
            "Ad-Görsel Uyuşmazlığı (×5)",
            f"Kart '{title}', dosya '{file_name}'.",
            5,
            0.65,
            {"file_name": file_name, "title_tokens": sorted(title_toks)},
        )

    return DetectionResult(False, "", "", 0, 0.0, {})


def probe_image_quality(
    img_url: str,
    deadline: Optional[Deadline] = None,
    *,
    kind: str = "card",
    timeout: float = 3.0,
) -> Tuple[bool, str, dict]:
    """Görseli indirip boyut, oran, keskinlik ve kontrast açısından denetler."""
    if not img_url:
        return True, "görsel yok", {"kind": kind}

    fetched = net.get(img_url, deadline=deadline, timeout=timeout, retries=0, max_bytes=S.max_image_bytes)
    if not fetched.ok or not fetched.content:
        return True, f"görsel {fetched.error or f'HTTP {fetched.status}'}", {"status": fetched.status}

    if Image is None or ImageFilter is None:
        if len(fetched.content) < 4500:
            return True, f"çok küçük görsel ({len(fetched.content)}B)", {"bytes": len(fetched.content)}
        return False, "ok", {"bytes": len(fetched.content)}

    try:
        with Image.open(io.BytesIO(fetched.content)) as raw_im:
            fmt = (raw_im.format or "").upper()
            gray = raw_im.convert("L")
            w, h = gray.size
            min_side = 64 if kind == "icon" else 110
            max_ratio = 1.6 if kind == "icon" else (4.2 if kind == "banner" else 2.8)
            edge_threshold = 7.0 if kind == "banner" else (8.0 if kind == "icon" else 9.5)

            if min(w, h) < min_side:
                return True, f"düşük çözünürlük ({w}×{h})", {"w": w, "h": h, "format": fmt}

            ratio = max(w, h) / max(1, min(w, h))
            if ratio > max_ratio:
                return True, f"oran/kırpma riski ({w}×{h})", {"w": w, "h": h, "ratio": round(ratio, 2)}

            small = gray.resize((160, max(1, int(160 * h / max(1, w)))))
            edges = small.filter(ImageFilter.FIND_EDGES)
            hist = edges.histogram()
            total = sum(hist) or 1
            mean_edge = sum(i * c for i, c in enumerate(hist)) / total

            if mean_edge < edge_threshold:
                return True, f"bulanık görsel (keskinlik {mean_edge:.1f})", {"w": w, "h": h, "edge": round(mean_edge, 2)}

            if ImageStat is not None:
                stddev = ImageStat.Stat(small).stddev[0]
                if stddev < 12.0:
                    return True, f"düşük kontrast/boş kare (std {stddev:.1f})", {"w": w, "h": h, "std": round(stddev, 2)}

            return False, "ok", {"w": w, "h": h, "edge": round(mean_edge, 2), "format": fmt}
    except Exception:
        return False, "atlandı", {"kind": kind}


def _clean_text_for_typo_scan(text: str) -> str:
    cleaned = _URL_OR_EMAIL_RX.sub(" ", text or "")
    cleaned = _HEX_OR_CODE_RX.sub(" ", cleaned)
    return cleaned


def scan_typos_text_items(items: Iterable[Tuple[str, str]], limit: int = 30) -> List[Tuple[str, str]]:
    """(kaynak_etiketi, metin) çiftlerinde encoding, boşluk, tekrar ve Türkçe yazım hatalarını tarar."""
    issues: List[Tuple[str, str]] = []
    seen = set()
    brand_terms = S.brand_terms

    for src_tag, raw_txt in items:
        txt = re.sub(r"\s+", " ", (raw_txt or "")).strip()
        if not (2 <= len(txt) <= 220):
            continue

        found_fixes: List[str] = []
        if _MOJIBAKE_RX.search(txt):
            found_fixes.append("bozuk karakter (encoding)")

        scannable = _clean_text_for_typo_scan(txt)
        if _SPACE_BEFORE_PUNCT_RX.search(scannable) or _DOUBLE_SPACE_RX.search(scannable):
            found_fixes.append("boşluk/noktalama")

        for m in _REPEAT_WORD_RX.finditer(scannable.lower()):
            if m.group(1) not in brand_terms:
                found_fixes.append("tekrarlanan kelime")
                break

        for word in _WORD_RX.findall(scannable.lower()):
            if word in brand_terms:
                continue
            if word in TYPO_MAP and word != TYPO_MAP[word]:
                found_fixes.append(f"'{word}' -> '{TYPO_MAP[word]}'")
                continue
            stem = strip_tr_suffix(word)
            if stem != word and stem in TYPO_MAP:
                suffix = word[len(stem) :]
                found_fixes.append(f"'{word}' -> '{TYPO_MAP[stem]}{suffix}'")

        if found_fixes:
            key = f"{txt[:45]}|{'|'.join(found_fixes[:2])}"
            if key not in seen:
                seen.add(key)
                issues.append((txt[:65], f"[{src_tag}] " + ", ".join(found_fixes[:3])))
        if len(issues) >= limit:
            break

    return issues


def scan_typos(soup: BeautifulSoup, limit: int = 30) -> List[Tuple[str, str]]:
    """BeautifulSoup ağacından başlık, meta, alt/aria ve görünür metinleri toplayıp yazım taraması yapar."""
    candidates: List[Tuple[str, str]] = []
    tags = soup.find_all(["title", "h1", "h2", "h3", "h4", "p", "li", "button", "a", "span", "label"])[:450]
    for tag in tags:
        txt = re.sub(r"\s+", " ", tag.get_text(" ", strip=True)).strip()
        if 2 <= len(txt) <= 220:
            candidates.append((tag.name, txt))

    for meta in soup.find_all("meta"):
        if (meta.get("name") or "").lower() == "description" and meta.get("content"):
            candidates.append(("meta", meta["content"].strip()))

    for el in soup.find_all(["img", "input"])[:120]:
        for attr in ("alt", "placeholder", "aria-label"):
            val = (el.get(attr) or "").strip()
            if len(val) >= 3:
                candidates.append((attr, val))

    return scan_typos_text_items(candidates, limit=limit)
