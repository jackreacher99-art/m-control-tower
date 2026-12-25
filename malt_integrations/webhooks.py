import hashlib
import time
from typing import Dict, Tuple


class AlertDeduplicator:
    def __init__(self, window_sec: int = 300):
        self.window_sec = window_sec
        self._seen: Dict[str, Tuple[float, int]] = {}

    def fingerprint(self, source: str, level: str, host: str, message: str) -> str:
        raw = f"{source}|{level}|{host}|{message.strip().lower()[:160]}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]

    def ingest(self, source: str, level: str, host: str, message: str, now: float | None = None) -> dict:
        ts = time.time() if now is None else now
        fp = self.fingerprint(source, level, host, message)
        prev = self._seen.get(fp)
        if prev and (ts - prev[0]) <= self.window_sec:
            count = prev[1] + 1
            self._seen[fp] = (prev[0], count)
            return {"duplicate": True, "fingerprint": fp, "repeat_count": count}
        self._seen[fp] = (ts, 1)
        return {"duplicate": False, "fingerprint": fp, "repeat_count": 1}
