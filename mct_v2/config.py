# -*- coding: utf-8 -*-
"""Ayarlar ve sabitler. Ayarlar her erişimde ortam değişkenlerinden okunur (Render panelinden değiştirilebilir, testlerde değiştirilebilir)."""
import os
import tempfile

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.7",
}


def _bool(name, default=False):
    v = os.getenv(name)
    return default if v is None else v.strip().lower() in ("1", "true", "yes", "on", "evet")


def _num(name, default, cast=float):
    try:
        return cast(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


def _list(name):
    return [x.strip().lower() for x in (os.getenv(name) or "").split(",") if x.strip()]


class _Settings:
    # --- ortam ve güvenlik
    @property
    def development(self): return (os.getenv("MCT_ENV") or "production").strip().lower() in ("dev", "development", "debug")
    @property
    def allow_private(self): return _bool("MCT_ALLOW_PRIVATE")            # YALNIZCA testler için; üretimde kapalı kalmalı
    @property
    def allowed_hosts(self): return _list("MCT_ALLOWED_HOSTS")            # doluysa yalnızca bu alan adları (ve alt alan adları) taranabilir
    @property
    def api_token(self): return (os.getenv("MCT_API_TOKEN") or "").strip()  # doluysa /api/* için X-API-Token zorunlu
    @property
    def rate_per_min(self): return _num("MCT_RATE_PER_MIN", 20, int)
    # --- zaman bütçeleri
    @property
    def scan_budget(self): return _num("MCT_SCAN_BUDGET", 25.0)
    @property
    def http_timeout(self): return _num("MCT_HTTP_TIMEOUT", 7.0)
    @property
    def http_retries(self): return _num("MCT_HTTP_RETRIES", 2, int)
    @property
    def backoff_base(self): return _num("MCT_BACKOFF_BASE", 0.35)
    @property
    def variant_timeout(self): return _num("MCT_VARIANT_TIMEOUT", 45.0)
    # --- boyut sınırları
    @property
    def max_page_bytes(self): return _num("MCT_MAX_PAGE_BYTES", 3_000_000, int)
    @property
    def max_image_bytes(self): return _num("MCT_MAX_IMAGE_BYTES", 4_000_000, int)
    # --- tarayıcı (headless) katmanı
    @property
    def headless_enabled(self): return _bool("MCT_ENABLE_HEADLESS")
    @property
    def min_static_cards(self): return _num("MCT_MIN_STATIC_CARDS", 4, int)
    # --- kalıcı veri (Render'da kalıcı disk bağlayıp yolunu verin; yoksa geçici klasör)
    @property
    def data_dir(self): return os.getenv("MCT_DATA_DIR") or os.path.join(tempfile.gettempdir(), "mct_data")
    # --- skor
    @property
    def score_mode(self): return (os.getenv("MCT_SCORE_MODE") or "v2").strip().lower()   # v2 | legacy
    @property
    def brand_terms(self): return set(_list("MCT_BRAND_TERMS")) | {"casino", "vip", "slot", "bonus", "bet", "jackpot", "megaways", "evolution", "pragmatic", "netent"}


S = _Settings()

ERROR_KEYWORDS = (
    "game not available", "provider error", "under maintenance",
    "temporarily unavailable", "session expired", "launch error",
    "saglayici hatasi", "bakimda", "oyun bulunamadi", "geo blocked",
    "launch_url\":null", "launch_url\": null", "invalid_session",
    "maintenance_mode", "game_disabled",
)
BOT_BLOCK_SIGNS = ("just a moment", "attention required", "cf-chl", "captcha", "access denied", "request blocked", "are you a robot", "ddos protection")
LOGIN_PATHS = ("login", "giris", "signin", "sign-in", "oturum", "uyelik", "auth")

NAV_WORDS = {
    "ana sayfa", "canlı casino", "canli casino", "slotlar", "canlı bahis",
    "canli bahis", "poker", "kahve", "tombala", "zeppelin", "plinko",
    "kazı kazan", "kazi kazan", "sanal oyunlar", "adil oyunlar",
    "sadakat programı", "sadakat programi", "turnuvalar", "promosyonlar",
    "favorilerim", "son kazananlar", "spor", "casino", "bonus",
    "yeni oyunlar", "popüler", "populer",
}
BANNER_WORDS = {
    "promosyon", "promosyonlar", "çekiliş", "cekilis", "yarışma", "yarisma",
    "turnuva", "bonus", "hediye", "kampanya", "yılbaşı", "yilbasi", "vip",
    "hepsini göster", "hepsini goster", "sayfaya git", "slider", "banner",
}
GENERIC_ICON_WORDS = {
    "products", "product", "fire", "dealer", "jackpot", "playing",
    "cards", "heart", "scroll", "down", "slot", "machine", "new",
    "icon", "logo", "banner", "thumb", "menu", "nav", "egt", "evolution",
    "pragmatic", "netent", "playtech", "live", "casino", "games", "game",
    "cdn", "assets", "uploads", "images", "img", "webp", "jpg", "png",
    "thumbnail", "small", "medium", "large", "mobile", "desktop", "cover", "poster", "tile", "card", "square", "avif", "jpeg",
}
VERSION_MARKERS = {
    "xmas", "christmas", "deluxe", "megaways", "dx", "hd", "classic", "plus", "gold", "reborn", "remastered",
    "bonus", "buy", "original", "extreme", "xtreme", "turbo", "ultimate", "special", "royale", "mobile",
}
TYPO_MAP = {
    "yanlis": "yanlış", "icin": "için", "lutfen": "lütfen",
    "tesekkur": "teşekkür", "tesekkurler": "teşekkürler",
    "odeme": "ödeme", "odemeler": "ödemeler", "girisi": "girişi",
    "kayit": "kayıt", "guvenlik": "güvenlik", "guvenli": "güvenli",
    "yarisma": "yarışma", "cekilis": "çekiliş", "odul": "ödül",
    "oduller": "ödüller", "uyelik": "üyelik", "sifre": "şifre",
    "hesabim": "hesabım", "canli": "canlı", "hosgeldin": "hoş geldin",
    "hos geldiniz": "hoş geldiniz", "yatirim": "yatırım",
    "yatirimlar": "yatırımlar", "baglanti": "bağlantı", "erisim": "erişim",
}
# Türkçe ek listesi (morfoloji farkındalıklı yazım kontrolü için; uzun ekler önce denenir)
TR_SUFFIXES = sorted(
    ["lar", "ler", "ları", "leri", "ımız", "imiz", "umuz", "ümüz", "ınız", "iniz", "unuz", "ünüz", "da", "de", "dan", "den", "ta", "te", "tan", "ten",
     "ın", "in", "un", "ün", "nın", "nin", "nun", "nün", "ya", "ye", "yı", "yi", "yu", "yü", "la", "le", "yla", "yle", "ım", "im", "um", "üm", "ız", "iz", "uz", "üz", "a", "e", "ı", "i", "u", "ü"],
    key=len, reverse=True)
