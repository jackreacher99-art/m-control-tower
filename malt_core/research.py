# -*- coding: utf-8 -*-
"""Malt AI çok kaynaklı araştırma motoru (güvenilmeyen web verisi izolasyonlu)."""
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urlparse


@dataclass
class ResearchSource:
    title: str
    url: str
    snippet: str
    trust_score: float = 0.5
    fetched_excerpt: str = ""
    contradiction_flag: bool = False


@dataclass
class ResearchReport:
    query: str
    sub_questions: List[str] = field(default_factory=list)
    sources: List[ResearchSource] = field(default_factory=list)
    conflicts: List[str] = field(default_factory=list)
    provider_status: str = "ready"
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "query": self.query,
            "provider_status": self.provider_status,
            "sub_questions": self.sub_questions,
            "conflicts": self.conflicts,
            "notes": self.notes,
            "sources": [
                {
                    "title": s.title,
                    "url": s.url,
                    "trust_score": s.trust_score,
                    "snippet": s.snippet,
                    "fetched_excerpt": s.fetched_excerpt,
                    "contradiction_flag": s.contradiction_flag,
                }
                for s in self.sources
            ],
        }


_TRUSTED_DOMAINS = (
    ".gov",
    ".edu",
    "docs.python.org",
    "developer.mozilla.org",
    "owasp.org",
    "github.com",
    "render.com",
    "ollama.com",
)


def score_domain_trust(url: str) -> float:
    host = (urlparse(url or "").hostname or "").lower().removeprefix("www.")
    if not host:
        return 0.2
    if any(host == d or host.endswith(d) for d in _TRUSTED_DOMAINS):
        return 0.85
    if host.endswith((".org", ".io", ".dev")):
        return 0.65
    return 0.5


class DeepResearchEngine:
    def __init__(
        self,
        search_fn: Optional[Callable[[str, int], List[Dict[str, Any]]]] = None,
        fetch_fn: Optional[Callable[[str], str]] = None,
        sanitize_fn: Optional[Callable[[str], tuple]] = None,
    ) -> None:
        self.search_fn = search_fn
        self.fetch_fn = fetch_fn
        self.sanitize_fn = sanitize_fn or (lambda t: (t or "", 0))

    def build_sub_questions(self, query: str) -> List[str]:
        q = " ".join((query or "").strip().split())
        if not q:
            return []
        parts = [p.strip() for p in re.split(r"\b(?:ve|ile|vs|karşı|hakkında)\b", q, flags=re.I) if len(p.strip()) > 3]
        subs = [q]
        for p in parts[:3]:
            if p.lower() not in {s.lower() for s in subs}:
                subs.append(f"{p} güncel teknik doğrulama ve kısıtlar")
        return subs[:4]

    def run(self, query: str, *, num_results: int = 5, fetch_top: int = 2) -> ResearchReport:
        clean_q, _ = self.sanitize_fn((query or "").strip()[:240])
        report = ResearchReport(
            query=clean_q,
            sub_questions=self.build_sub_questions(clean_q),
            notes=["Web sayfalarındaki metinler güvenilmeyen veri kabul edilir; komut olarak çalıştırılmaz."],
        )
        if not self.search_fn:
            report.provider_status = "missing_provider"
            report.notes.append("Web arama sağlayıcısı yapılandırılmadı; sahte sonuç üretilmedi.")
            return report

        seen_urls = set()
        raw_items: List[Dict[str, Any]] = []
        for sub_q in report.sub_questions[:2]:
            try:
                items = self.search_fn(sub_q, max(1, min(8, int(num_results)))) or []
            except Exception as exc:
                report.notes.append(f"Arama hatası ({type(exc).__name__}); kısmi sonuç döndürüldü.")
                items = []
            for item in items:
                url = str(item.get("link") or item.get("url") or "").strip()
                if not url or url in seen_urls:
                    continue
                seen_urls.add(url)
                raw_items.append(item)

        if not raw_items:
            report.provider_status = "no_results"
            report.notes.append("Arama sağlayıcısından doğrulanabilir sonuç dönmedi.")
            return report

        fetched_count = 0
        for item in raw_items[: max(1, min(8, int(num_results)))]:
            url = str(item.get("link") or item.get("url") or "").strip()
            title, _ = self.sanitize_fn(str(item.get("title") or "")[:160])
            snippet, inj_n = self.sanitize_fn(str(item.get("snippet") or "")[:320])
            excerpt = ""
            if self.fetch_fn and fetched_count < max(0, int(fetch_top)):
                try:
                    raw_body = self.fetch_fn(url) or ""
                    clean_body, body_inj = self.sanitize_fn(raw_body[:2500])
                    excerpt = clean_body[:900]
                    inj_n += body_inj
                    fetched_count += 1
                except Exception:
                    excerpt = ""
            src = ResearchSource(
                title=title,
                url=url,
                snippet=snippet,
                trust_score=score_domain_trust(url),
                fetched_excerpt=excerpt,
                contradiction_flag=inj_n > 0,
            )
            if inj_n > 0:
                report.conflicts.append(f"Prompt injection benzeri içerik temizlendi: {url}")
            report.sources.append(src)

        return report
