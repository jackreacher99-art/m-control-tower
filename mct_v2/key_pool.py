# -*- coding: utf-8 -*-
"""SerperPool v2 - sağlık metrikli anahtar havuzu.
- 401/402/403/429 alan anahtar KALICI sayılmaz: hata sayacıyla üstel büyüyen soğuma (cooldown) süresine alınır, süre dolunca yeniden denenir.
- Anahtarlar hiçbir zaman loga/istemciye açık yazılmaz (ilk 3 + son 3 karakter).
- Sorgu bazlı TTL önbellek + tarama bazlı tekilleştirme (aynı sorgu aynı taramada iki kez kota harcamaz).
- Tüm anahtarlar soğumadaysa PoolExhausted(retry_after) fırlatır; sessizce 'Aktif' denmez."""
import os
import threading
import time

import requests

from .core import DeadlineExceeded, log, mask_key, redact

# durum kodu -> (taban saniye, üst sınır saniye); gerçek süre = taban * 2^(ardışık_hata-1)
COOLDOWNS = {429: (30, 600), 402: (3600, 21600), 401: (1800, 21600), 403: (1800, 21600)}
URL = "https://google.serper.dev/search"


class PoolExhausted(RuntimeError):
    def __init__(self, retry_after):
        super().__init__(f"Tüm Serper anahtarları soğumada (≈{int(retry_after)} sn sonra yeniden denenebilir).")
        self.retry_after = retry_after


class _Key:
    __slots__ = ("key", "fails", "soft", "until", "last_status", "ok", "bad")

    def __init__(self, key):
        self.key, self.fails, self.soft, self.until, self.last_status, self.ok, self.bad = key, 0, 0, 0.0, None, 0, 0


def _default_post(url, headers, payload, timeout):
    r = requests.post(url, headers=headers, json=payload, timeout=timeout)
    if r.status_code == 200:
        try:
            return 200, r.json()
        except ValueError:
            return 502, None
    return r.status_code, None


class SerperPool:
    def __init__(self, keys=None, *, http_post=None, clock=time.monotonic, cache_ttl=600, env_vars=("SERPER_API_KEYS", "SERPER_API_KEY")):
        if keys is None:
            raw = ""
            for name in env_vars:
                val = (os.getenv(name) or "").strip()
                if val:
                    raw = val
                    break
            keys = [k.strip() for k in raw.split(",") if k.strip()]
        self._keys = [_Key(k) for k in dict.fromkeys(keys)]
        self._post, self._clock, self._ttl = http_post or _default_post, clock, cache_ttl
        self._cache, self._idx, self._lock = {}, 0, threading.Lock()
        self.metrics = {"requests": 0, "ok": 0, "cache_hits": 0, "fallbacks": 0, "failures": {}}

    @property
    def enabled(self):
        return bool(self._keys)

    @property
    def count(self):
        return len(self._keys)

    def healthy_count(self):
        now = self._clock()
        return sum(1 for k in self._keys if k.until <= now)

    # ---- iç yardımcılar
    def _acquire(self):
        with self._lock:
            now, n = self._clock(), len(self._keys)
            for i in range(n):
                k = self._keys[(self._idx + i) % n]
                if k.until <= now:
                    self._idx = (self._idx + i + 1) % n
                    return k
        return None

    def _soonest(self):
        now = self._clock()
        return max(0.0, min((k.until - now for k in self._keys), default=0.0))

    def _fail(self, k, status):
        base, cap = COOLDOWNS[status]
        with self._lock:
            k.fails += 1
            k.bad += 1
            cd = min(cap, base * (2 ** (k.fails - 1)))
            k.until, k.last_status = self._clock() + cd, status
            self.metrics["failures"][str(status)] = self.metrics["failures"].get(str(status), 0) + 1
            self.metrics["fallbacks"] += 1
        log.warning("serper anahtar=%s HTTP %s -> %s sn soğuma (ardışık hata=%s)", mask_key(k.key), status, int(cd), k.fails)

    def _soft_fail(self, k, why):
        with self._lock:
            k.soft += 1
            k.bad += 1
            k.last_status = why
            if k.soft >= 3:                      # üst üste 3 ağ/5xx hatası: kısa süre dinlendir
                k.until, k.soft = self._clock() + 20, 0
        log.info("serper anahtar=%s geçici hata: %s", mask_key(k.key), why)

    def _ok(self, k):
        with self._lock:
            k.fails, k.soft, k.last_status, k.ok = 0, 0, 200, k.ok + 1
            self.metrics["ok"] += 1

    # ---- genel API
    def search(self, query, num=5, timeout=8, deadline=None, scan_cache=None):
        if not self._keys:
            raise RuntimeError("Serper API key tanımlı değil.")
        ck = (" ".join(str(query).lower().split()), int(num))
        if scan_cache is not None and ck in scan_cache:
            return scan_cache[ck]
        now = self._clock()
        hit = self._cache.get(ck)
        if hit and now - hit[0] < self._ttl:
            self.metrics["cache_hits"] += 1
            return hit[1]
        for _ in range(len(self._keys)):
            k = self._acquire()
            if k is None:
                break
            to = deadline.clip(timeout) if deadline else timeout       # DeadlineExceeded çağırana yükselir
            self.metrics["requests"] += 1
            try:
                status, data = self._post(URL, {"X-API-KEY": k.key, "Content-Type": "application/json"}, {"q": query, "num": num}, to)
            except DeadlineExceeded:
                raise
            except requests.Timeout:
                self._soft_fail(k, "timeout")
                continue
            except Exception as e:
                self._soft_fail(k, redact(type(e).__name__))
                continue
            if status == 200:
                self._ok(k)
                self._cache[ck] = (self._clock(), data)
                if len(self._cache) > 200:
                    self._cache.pop(next(iter(self._cache)))
                if scan_cache is not None:
                    scan_cache[ck] = data
                return data
            if status in COOLDOWNS:
                self._fail(k, status)
                continue
            if status >= 500:
                self._soft_fail(k, f"HTTP {status}")
                continue
            raise RuntimeError(f"Serper HTTP {status}")
        raise PoolExhausted(self._soonest())

    def status(self):
        """Maskelenmiş sağlık özeti (yönetim ekranı ve tanılama için)."""
        now = self._clock()
        return {
            "enabled": self.enabled, "total": self.count, "healthy": self.healthy_count(),
            "keys": [{"key": mask_key(k.key), "state": "hazır" if k.until <= now else "soğumada",
                      "cooldown_left_sec": int(max(0, k.until - now)), "last_status": k.last_status,
                      "consecutive_fails": k.fails, "ok": k.ok, "bad": k.bad} for k in self._keys],
            "metrics": dict(self.metrics), "cache_entries": len(self._cache),
        }

    def badge(self):
        """Arayüzdeki 'Serper:' rozeti için kısa metin."""
        if not self.enabled:
            return "Pasif"
        h = self.healthy_count()
        return f"Havuz ({self.count} key, {h} sağlıklı)" if h else f"Havuz soğumada ({self.count} key, ≈{int(self._soonest())} sn)"


_POOL = None
_POOL_SIG = None


def get_pool():
    """Ortam değişkenleri değişirse havuz yeniden kurulur (Render'da ayar değişince yeniden başlatma gerekmez)."""
    global _POOL, _POOL_SIG
    sig = (os.getenv("SERPER_API_KEYS"), os.getenv("SERPER_API_KEY"))
    if _POOL is None or sig != _POOL_SIG:
        _POOL, _POOL_SIG = SerperPool(), sig
    return _POOL
