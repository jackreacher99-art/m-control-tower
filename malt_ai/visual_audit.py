# -*- coding: utf-8 -*-
"""Malt AI Visual Content Intelligence - Kart başlığı, OCR ve görsel hash denetimi."""

from dataclasses import dataclass
import re
from typing import Dict, Iterable, List, Optional


def normalize_game_label(text: str) -> str:
    """Büyük/küçük harf ve noktalama farklarını normalize eder."""
    cleaned = re.sub(r"[^0-9a-zçğıöşü ]+", " ", (text or "").lower())
    return " ".join(cleaned.split())


def levenshtein_ratio(a: str, b: str) -> float:
    """Normalize edilmiş iki metin arasındaki benzerlik oranını [0.0, 1.0] döndürür."""
    sa, sb = normalize_game_label(a), normalize_game_label(b)
    if not sa and not sb:
        return 1.0
    if not sa or not sb:
        return 0.0
    dp = list(range(len(sb) + 1))
    for i, ca in enumerate(sa, 1):
        prev = dp[0]
        dp[0] = i
        for j, cb in enumerate(sb, 1):
            cur = dp[j]
            cost = 0 if ca == cb else 1
            dp[j] = min(dp[j] + 1, dp[j - 1] + 1, prev + cost)
            prev = cur
    dist = dp[-1]
    return max(0.0, 1.0 - dist / max(len(sa), len(sb)))


@dataclass
class CardAuditFinding:
    card_title: str
    ocr_text: str
    severity: str
    confidence: float
    reason: str
    needs_verification: bool = True


def audit_game_cards(cards: Iterable[Dict[str, Optional[str]]]) -> List[CardAuditFinding]:
    """Oyun kartlarını DOM başlığı, OCR metni, bozukluk durumu ve SHA-256 tekrarı açısından inceler."""
    items = [c for c in (cards or []) if isinstance(c, dict)]
    hash_counts: Dict[str, int] = {}
    for item in items:
        h = (item.get("image_sha256") or "").strip().lower()
        if h:
            hash_counts[h] = hash_counts.get(h, 0) + 1

    findings: List[CardAuditFinding] = []
    for item in items:
        title = (item.get("title") or "").strip()
        ocr = (item.get("ocr_text") or "").strip()
        img_hash = (item.get("image_sha256") or "").strip().lower()
        broken = bool(item.get("broken"))

        if broken or not img_hash:
            findings.append(
                CardAuditFinding(
                    card_title=title or "(Başlıksız)",
                    ocr_text=ocr,
                    severity="High",
                    confidence=0.85,
                    reason="Görsel eksik, yüklenememiş veya bozuk (doğrulama gerekli).",
                    needs_verification=True,
                )
            )
            continue

        if not title:
            findings.append(
                CardAuditFinding(
                    card_title="(Başlıksız)",
                    ocr_text=ocr,
                    severity="Medium",
                    confidence=0.70,
                    reason="DOM kart başlığı okunamadı (doğrulama gerekli).",
                    needs_verification=True,
                )
            )
            continue

        if hash_counts.get(img_hash, 0) > 1:
            findings.append(
                CardAuditFinding(
                    card_title=title,
                    ocr_text=ocr,
                    severity="Medium",
                    confidence=0.75,
                    reason="Aynı görsel SHA-256 hash değeri birden fazla kartta tekrarlanıyor.",
                    needs_verification=True,
                )
            )

        if ocr:
            ratio = levenshtein_ratio(title, ocr)
            if ratio < 0.75:
                sev = "High" if ratio < 0.5 else "Medium"
                findings.append(
                    CardAuditFinding(
                        card_title=title,
                        ocr_text=ocr,
                        severity=sev,
                        confidence=round(min(0.95, max(0.35, 1.0 - ratio)), 2),
                        reason=(
                            f"Başlık ile OCR metni arasında uyuşmazlık şüphesi "
                            f"(benzerlik={ratio:.2f}; referans katalog doğrulaması gerekli)."
                        ),
                        needs_verification=True,
                    )
                )

    return findings
