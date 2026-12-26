# -*- coding: utf-8 -*-
"""Malt AI çok katmanlı hafıza yardımcıları."""
from dataclasses import dataclass
from typing import Dict, List, Optional


@dataclass
class MemoryItem:
    layer: str          # "short_term" | "long_term" | "project" | "operational"
    key: str
    content: str
    approved: bool = False
    source: str = "user"


class MemoryStore:
    def __init__(self) -> None:
        self._items: List[MemoryItem] = []

    def add(self, item: MemoryItem) -> MemoryItem:
        text_norm = " ".join((item.content or "").strip().lower().split())
        for existing in self._items:
            if existing.layer == item.layer and " ".join(existing.content.lower().split()) == text_norm:
                existing.approved = existing.approved or item.approved
                return existing
        self._items.append(item)
        return item

    def query(self, term: str, *, layer: Optional[str] = None, approved_only: bool = False, limit: int = 10) -> List[MemoryItem]:
        needle = (term or "").strip().lower()
        out: List[MemoryItem] = []
        for item in reversed(self._items):
            if layer and item.layer != layer:
                continue
            if approved_only and not item.approved:
                continue
            if not needle or needle in item.content.lower() or needle in item.key.lower():
                out.append(item)
            if len(out) >= limit:
                break
        return out

    def prompt_context(self, approved_notes: List[str], operational_notes: Optional[List[str]] = None) -> Dict[str, List[str]]:
        return {
            "approved_long_term": [n.strip() for n in (approved_notes or []) if n and n.strip()][:20],
            "operational_hints": [n.strip() for n in (operational_notes or []) if n and n.strip()][:10],
        }
