# -*- coding: utf-8 -*-
"""Malt AI Visual Content Intelligence - Başlık/OCR ve hash doğrulama yardımcıları."""

import re
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional


def normalize_game_label(text: str) -> str:
    cleaned = re.sub(r"[^0-9a-zçğıöşü ]+", " ", (text or "").lower())
    return " ".join(cleaned.split())


def levenshtein_ratio(a: str, b: str) -> float:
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
    items = list(cards)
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
            findings.append(CardAuditFinding(title or "(Başlıksız)", ocr, "High", 0.85, "Görsel eksik veya bozuk."))
            continue
        if not title:
            findings.append(CardAuditFinding(title or "(Başlıksız)", ocr, "Medium", 0.70, "DOM kart başlığı okunamadı."))
            continue
        if hash_counts.get(img_hash, 0) > 1:
            findings.append(CardAuditFinding(title, ocr, "Medium", 0.75, "Aynı görsel hash'i birden fazla kartta tekrarlanıyor."))
        if ocr:
            ratio = levenshtein_ratio(title, ocr)
            if ratio < 0.75:
                sev = "High" if ratio < 0.5 else "Medium"
                findings.append(
                    CardAuditFinding(
                        title,
                        ocr,
                        sev,
                        round(1.0 - ratio, 2),
                        f"Başlık ile OCR metni uyuşmazlık şüphesi (benzerlik={ratio:.2f}; referans katalog doğrulaması gerekli).",
                    )
                )
    return findings
