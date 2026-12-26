# -*- coding: utf-8 -*-
"""Malt AI hibrit RAG bilgi tabanı (ek DB zorlamayan modüler katman)."""
import math
import re
from typing import Dict, Iterable, List

from malt_core.document_processor import extract_document_chunks


_TOKEN_RX = re.compile(r"[a-z0-9çğıöşü_]{2,}", re.I)


def _tokens(text: str) -> List[str]:
    return [t.lower() for t in _TOKEN_RX.findall(text or "")]


class KnowledgeBase:
    def __init__(self) -> None:
        self._chunks: List[Dict[str, object]] = []
        self._seen_docs = set()

    def ingest_document(self, name: str, content: str, *, replace_existing: bool = True) -> int:
        chunks = extract_document_chunks(name, content)
        if not chunks:
            return 0
        doc_id = chunks[0]["doc_id"]
        if replace_existing:
            self._chunks = [c for c in self._chunks if c["doc_id"] != doc_id]
        self._seen_docs.add(doc_id)
        self._chunks.extend(chunks)
        return len(chunks)

    def ingest_files(self, files: Iterable[Dict[str, str]]) -> int:
        total = 0
        for f in files or []:
            total += self.ingest_document(str(f.get("name") or "ek"), str(f.get("text") or ""))
        return total

    def search(self, query: str, *, top_k: int = 4) -> List[Dict[str, object]]:
        q_tokens = _tokens(query)
        if not q_tokens or not self._chunks:
            return []
        q_set = set(q_tokens)
        scored = []
        for chunk in self._chunks:
            text = str(chunk["text"])
            t_tokens = _tokens(text)
            if not t_tokens:
                continue
            overlap = sum(1 for tok in t_tokens if tok in q_set)
            if overlap == 0:
                continue
            coverage = len(set(t_tokens) & q_set) / max(1, len(q_set))
            score = (overlap / math.sqrt(len(t_tokens) + 1)) + coverage * 1.5
            scored.append((score, chunk))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [
            {
                "doc_id": c["doc_id"],
                "source": c["source"],
                "chunk_index": c["chunk_index"],
                "score": round(score, 4),
                "text": c["text"][:1200],
            }
            for score, c in scored[: max(1, int(top_k))]
        ]
