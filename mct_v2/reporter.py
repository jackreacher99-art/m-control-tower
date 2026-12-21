# -*- coding: utf-8 -*-
"""mct_v2 raporlama ve regresyon katmanı: skor, diff, TSV ve yönetici notu."""
from __future__ import annotations

import hashlib
import json
import os
import re
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .config import S
from .core import log, redact

_MEMORY_SNAPSHOTS: Dict[str, dict] = {}


def project_key_from_host(host: str) -> str:
    cleaned = (host or "").strip().lower()
    cleaned = re.sub(r"\d+", "", cleaned)
    return cleaned or (host or "default").strip().lower()


def _snapshot_path(project_key: str) -> str:
    safe = re.sub(r"[^a-z0-9._-]+", "_", project_key or "default")[:80]
    return os.path.join(S.data_dir, "snapshots", f"{safe}.json")


def _load_previous_snapshot(project_key: str) -> Optional[dict]:
    path = _snapshot_path(project_key)
    try:
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
                if isinstance(data, dict):
                    return data
    except Exception as e:
        log.warning("snapshot okuma hatası (%s): %s", project_key, redact(type(e).__name__))
    return _MEMORY_SNAPSHOTS.get(project_key)


def _save_snapshot(project_key: str, payload: dict) -> None:
    _MEMORY_SNAPSHOTS[project_key] = payload
    path = _snapshot_path(project_key)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp_path = f"{path}.tmp"
        with open(tmp_path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False)
        os.replace(tmp_path, path)
    except Exception as e:
        log.info("snapshot disk yedeğe geçemedi (%s): %s", project_key, redact(type(e).__name__))


def compute_diff(
    host: str,
    current_cards: Sequence[Tuple[str, str]],
    current_broken_games: Iterable[str],
    *,
    score: Optional[int] = None,
) -> Tuple[str, dict]:
    """Önceki taramayla kart, kırık oyun ve puan farkını hesaplar."""
    key = project_key_from_host(host)
    prev = _load_previous_snapshot(key)

    card_hashes = sorted(
        hashlib.sha1(f"{title}|{img}".encode("utf-8")).hexdigest()
        for title, img in current_cards
    )
    broken_list = sorted({str(g).strip() for g in current_broken_games if str(g).strip()})

    curr_record = {
        "host": host,
        "cards": card_hashes,
        "broken_games": broken_list,
        "score": score,
    }
    _save_snapshot(key, curr_record)

    if not prev:
        return "İlk Tarama", {"is_first": True, "new_cards": 0, "new_broken": 0, "resolved_broken": 0, "score_delta": 0}

    prev_cards = set(prev.get("cards") or [])
    prev_broken = set(prev.get("broken_games") or [])
    curr_cards_set = set(card_hashes)
    curr_broken_set = set(broken_list)

    new_cards = len(curr_cards_set - prev_cards)
    new_broken = len(curr_broken_set - prev_broken)
    resolved_broken = len(prev_broken - curr_broken_set)

    prev_score = prev.get("score")
    score_delta = (score - prev_score) if (score is not None and isinstance(prev_score, int)) else 0

    parts: List[str] = []
    if new_cards:
        parts.append(f"+{new_cards} kart")
    if new_broken:
        parts.append(f"+{new_broken} kırık oyun")
    if resolved_broken:
        parts.append(f"-{resolved_broken} düzeldi")
    if score is not None and isinstance(prev_score, int) and score_delta != 0:
        sign = "+" if score_delta > 0 else ""
        parts.append(f"puan {sign}{score_delta}")

    summary = " | ".join(parts) if parts else "Değişiklik Yok"
    return summary, {
        "is_first": False,
        "new_cards": new_cards,
        "new_broken": new_broken,
        "resolved_broken": resolved_broken,
        "score_delta": score_delta,
    }


def calculate_score(
    *,
    broken_games_count: int,
    mismatch_penalty_total: int,
    blurry_images_count: int,
    typo_issues_count: int,
    broken_links_count: int,
) -> int:
    if S.score_mode == "legacy":
        penalty = (
            broken_games_count * 12
            + mismatch_penalty_total
            + blurry_images_count * 7
            + typo_issues_count * 4
            + broken_links_count * 6
        )
        return max(0, 100 - min(96, penalty))

    # v2: kırık oyun ve uyuşmazlık ağırlığını korurken yazım/link gürültüsünün tabanı ezmesini sınırlar
    game_pen = min(48, broken_games_count * 12)
    mis_pen = min(24, mismatch_penalty_total)
    img_pen = min(14, blurry_images_count * 7)
    typo_pen = min(8, typo_issues_count * 2)
    link_pen = min(6, broken_links_count * 3)
    total = game_pen + mis_pen + img_pen + typo_pen + link_pen
    return max(0, 100 - min(96, total))


def _clean_tsv_cell(val: object) -> str:
    return re.sub(r"[\t\r\n]+", " ", str(val or "")).strip()


def build_tsv(
    *,
    broken_games: Sequence[Tuple[str, str, str]],
    review_cards: Sequence[Tuple[str, str]],
    blurry_images: Sequence[Tuple[str, str]],
    typo_issues: Sequence[Tuple[str, str]],
    real_broken_links: Sequence[Tuple[str, str]],
    icons: Sequence[dict],
    creative_ideas: Sequence[dict],
    prompt_builder,
) -> str:
    rows = ["Önem\tAlan\tBaşlık\tDetay\tPrompt"]

    def add(severity: str, area: str, title: str, detail: str, prompt: str) -> None:
        rows.append(
            "\t".join(
                _clean_tsv_cell(x)
                for x in (severity, area, title, detail, prompt)
            )
        )

    for g, p, r in broken_games[:25]:
        add("Kritik (×12)", "Oyun Açılış", g, f"{r} ({p})", "Sağlayıcı/iframe kontrol et")
    for g, d in review_cards[:25]:
        add("Yüksek (×8)", "Ad/Görsel", g, d, "Başlık ve görsel versiyonunu eşitle")
    for g, r in blurry_images[:25]:
        add("Yüksek (×7)", "Görsel Kalite", g, r, prompt_builder(g, "vitrin_fix", "ultra", "1:1"))
    for t, fix in typo_issues[:30]:
        add("Yüksek (×4)", "Yazım", t, fix, "İmla ve karakter düzeltmesi yap")
    for lbl, det in real_broken_links[:25]:
        add("Yüksek", "Link/Buton", lbl, det, "Yönlendirmeyi düzelt")
    for ic in icons:
        add("İkon", ic.get("source_type") or "ICON", ic.get("name") or "", "EN Prompt", ic.get("icon_prompt") or "")
    for ad in creative_ideas:
        add(
            "Revize",
            ad.get("segment") or "Vitrin",
            ad.get("title") or "",
            ad.get("issue_flag") or "OK",
            ad.get("prompt") or "",
        )
    return "\n".join(rows)


def build_manager_note(
    *,
    host: str,
    score: int,
    broken_games_count: int,
    mismatched_count: int,
    blurry_count: int,
    typo_count: int,
    sms_short: str,
    diff_summary: str,
) -> str:
    return (
        f"{host} | Puan {score}/100 | Oyun {broken_games_count} | "
        f"Eşleşme {mismatched_count} | Bulanık {blurry_count} | "
        f"Yazım {typo_count} | SMS {sms_short} | Fark: {diff_summary}"
    )
