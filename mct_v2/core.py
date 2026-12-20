# -*- coding: utf-8 -*-
"""Ortak altyapı: loglama, error_id, API hata sınıfları, toplam bütçe (Deadline), anahtar maskeleme."""
import logging
import re
import sys
import time
import uuid

log = logging.getLogger("mct")
if not log.handlers:
    _h = logging.StreamHandler(sys.stdout)
    _h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s mct: %(message)s"))
    log.addHandler(_h)
    log.setLevel(logging.INFO)
    log.propagate = True

_SECRET_RX = re.compile(r"(?i)(x-api-key|api[_-]?key|authorization|bearer|token)([\"'\s:=]+)([A-Za-z0-9._\-]{8,})")


def new_error_id():
    return uuid.uuid4().hex[:8]


def mask_key(key):
    key = str(key or "")
    return key[:3] + "…" + key[-3:] if len(key) > 8 else "***"


def redact(text):
    """Hata metinlerindeki anahtar/token benzeri değerleri maskeler (loga ve istemciye sızmasın)."""
    return _SECRET_RX.sub(lambda m: f"{m.group(1)}{m.group(2)}***", str(text))


class ApiError(Exception):
    """İstemciye güvenle gösterilebilecek, yapılandırılmış hata."""
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


class DeadlineExceeded(Exception):
    pass


class Deadline:
    """Toplam tarama bütçesi. Tüm dış çağrıların zaman aşımı kalan süreye göre kısılır."""
    def __init__(self, total, clock=time.monotonic):
        self.total, self._clock = float(total), clock
        self.started = clock()

    def elapsed(self):
        return self._clock() - self.started

    def remaining(self):
        return max(0.0, self.total - self.elapsed())

    @property
    def expired(self):
        return self.remaining() <= 0.0

    def clip(self, timeout, floor=0.3):
        """İstenen zaman aşımını kalan süreyle sınırlar. Süre bittiyse DeadlineExceeded."""
        rem = self.remaining()
        if rem <= 0:
            raise DeadlineExceeded()
        return max(floor, min(float(timeout), rem))

    def can_afford(self, seconds):
        return self.remaining() >= seconds
