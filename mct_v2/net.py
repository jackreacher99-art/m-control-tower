# -*- coding: utf-8 -*-
"""Güvenli HTTP katmanı.
- Her adımda (yönlendirmeler dahil) SSRF kontrolü: özel/yerel/link-local IP'ler ve kullanıcı bilgisi içeren adresler reddedilir.
- Yalnızca GET/HEAD için yeniden deneme (üstel backoff + jitter, Retry-After saygısı), her deneme toplam süre bütçesine (Deadline) göre kısılır.
- Gövde boyutu sınırlı okunur; karakter kodlaması düzgün çözülür (UTF-8 -> meta charset -> cp1254 -> latin-1).
Sınırlama: DNS çözümlemesi doğrulama ve bağlantı anında ayrı yapılır (TOCTOU). Tam DNS rebinding koruması için ağ düzeyinde çıkış kısıtlaması önerilir."""
import ipaddress
import random
import re
import socket
import time
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlparse

import requests

from .config import HEADERS, S
from .core import DeadlineExceeded, log, redact

_sleep = time.sleep          # testlerde değiştirilebilir
_dns_cache = {}              # host -> (zaman, güvenli_mi)
SAFE_PORTS = (None, 80, 443, 8080, 8443)


class UnsafeURL(ValueError):
    pass


def _ip_is_public(ip_text):
    ip = ipaddress.ip_address(ip_text.split("%")[0])
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global


def host_is_public(host):
    if S.allow_private:
        return True
    now = time.time()
    hit = _dns_cache.get(host)
    if hit and now - hit[0] < 60:
        return hit[1]
    try:
        infos = socket.getaddrinfo(host, None)
        ok = bool(infos) and all(_ip_is_public(i[4][0]) for i in infos)
    except Exception:
        ok = False
    _dns_cache[host] = (now, ok)
    return ok


def validate_url(url):
    p = urlparse(url or "")
    if p.scheme not in ("http", "https") or not p.hostname:
        raise UnsafeURL("Geçersiz adres (http/https gerekli).")
    if p.username or p.password:
        raise UnsafeURL("Kullanıcı bilgisi içeren adresler kabul edilmiyor.")
    try:
        port = p.port
    except ValueError:
        raise UnsafeURL("Geçersiz port.")
    if not S.allow_private and port not in SAFE_PORTS:
        raise UnsafeURL("Bu port taranamaz.")
    if not host_is_public(p.hostname):
        raise UnsafeURL("Özel/yerel ağ adresleri taranamaz.")
    return p


def scan_host_allowed(host):
    """MCT_ALLOWED_HOSTS doluysa yalnızca bu alan adları ve alt alan adları taranabilir (herkese açık dağıtımda önerilir)."""
    allowed = S.allowed_hosts
    if not allowed:
        return True
    h = (host or "").lower().removeprefix("www.")
    return any(h == a or h.endswith("." + a) for a in allowed)


def decode_body(content, headers):
    m = re.search(r"charset=([\w-]+)", (headers or {}).get("content-type", ""), re.I)
    if m:
        try:
            return content.decode(m.group(1), "replace")
        except LookupError:
            pass
    try:
        return content.decode("utf-8")
    except UnicodeDecodeError:
        pass
    m = re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", content[:4096], re.I)
    if m:
        try:
            return content.decode(m.group(1).decode("ascii", "ignore"), "replace")
        except LookupError:
            pass
    for enc in ("cp1254", "latin-1"):
        try:
            return content.decode(enc)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", "replace")


@dataclass
class Fetched:
    ok: bool = False
    status: int = 0
    url: str = ""
    content: bytes = b""
    headers: dict = field(default_factory=dict)
    elapsed: float = 0.0
    error: str = ""
    chain: list = field(default_factory=list)
    attempts: int = 0
    _text: str = None

    @property
    def text(self):
        if self._text is None:
            self._text = decode_body(self.content, self.headers)
        return self._text

    @property
    def content_type(self):
        return (self.headers.get("content-type") or "").lower()


def _read_limited(resp, max_bytes, wall):
    buf, t0 = bytearray(), time.monotonic()
    for chunk in resp.iter_content(16384):
        buf += chunk
        if len(buf) >= max_bytes or time.monotonic() - t0 > wall:
            break
    return bytes(buf[:max_bytes])


def _once(method, url, timeout, headers, max_bytes, allow_redirects, json_body):
    chain, cur = [], url
    for hop in range(6):
        validate_url(cur)
        r = requests.request(method, cur, headers={**HEADERS, **(headers or {})}, timeout=timeout, allow_redirects=False,
                             stream=True, json=json_body if hop == 0 else None)
        try:
            loc = r.headers.get("Location")
            if allow_redirects and r.status_code in (301, 302, 303, 307, 308) and loc:
                chain.append((cur, r.status_code))
                cur = urljoin(cur, loc)
                continue
            body = b"" if method.upper() == "HEAD" else _read_limited(r, max_bytes, max(timeout * 2, 3.0))
            return Fetched(ok=r.status_code < 400, status=r.status_code, url=cur, content=body,
                           headers={k.lower(): v for k, v in r.headers.items()}, chain=chain)
        finally:
            r.close()
    raise UnsafeURL("Çok fazla yönlendirme.")


def request(method, url, *, deadline=None, timeout=None, retries=None, headers=None, max_bytes=None,
            allow_redirects=True, json=None):
    """Asla istisna fırlatmaz; sonuç Fetched.error alanında gelir."""
    timeout = S.http_timeout if timeout is None else timeout
    retries = S.http_retries if retries is None else retries
    max_bytes = max_bytes or S.max_page_bytes
    idempotent = method.upper() in ("GET", "HEAD")
    tries = (retries + 1) if idempotent else 1
    t0, last_err, attempts = time.monotonic(), "", 0
    for attempt in range(tries):
        attempts += 1
        try:
            to = deadline.clip(timeout) if deadline else timeout
        except DeadlineExceeded:
            return Fetched(url=url, error="toplam süre bütçesi doldu", elapsed=time.monotonic() - t0, attempts=attempts - 1)
        try:
            res = _once(method, url, to, headers, max_bytes, allow_redirects, json)
        except UnsafeURL as e:
            return Fetched(url=url, error=f"güvensiz adres: {e}", elapsed=time.monotonic() - t0, attempts=attempts)
        except requests.Timeout:
            last_err = "zaman aşımı"
        except (requests.ConnectionError, requests.exceptions.ChunkedEncodingError) as e:
            last_err = "bağlantı hatası"
            log.info("net: bağlantı hatası %s (%s)", urlparse(url).netloc, redact(type(e).__name__))
        except requests.RequestException as e:
            return Fetched(url=url, error=redact(type(e).__name__), elapsed=time.monotonic() - t0, attempts=attempts)
        else:
            if res.status in (429, 502, 503, 504) and attempt < tries - 1:
                last_err = f"HTTP {res.status}"
                try:
                    ra = min(2.0, float(res.headers.get("retry-after", "")))
                except ValueError:
                    ra = 0.0
                delay = max(ra, S.backoff_base * (2 ** attempt))
            else:
                res.elapsed, res.attempts = time.monotonic() - t0, attempts
                return res
            if deadline:
                delay = min(delay, max(0.0, deadline.remaining() - 0.3))
            _sleep(delay)
            continue
        if attempt < tries - 1:
            delay = S.backoff_base * (2 ** attempt) * (0.75 + random.random() / 2)
            if deadline:
                delay = min(delay, max(0.0, deadline.remaining() - 0.3))
            _sleep(delay)
    return Fetched(url=url, error=last_err or "istek başarısız", elapsed=time.monotonic() - t0, attempts=attempts)


def get(url, **kw):
    return request("GET", url, **kw)


def head(url, **kw):
    return request("HEAD", url, **kw)
