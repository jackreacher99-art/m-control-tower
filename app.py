import base64
import difflib
import glob
import hashlib
import io
import os
import re
import tempfile
import threading
import time
import traceback
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import quote, urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from flask import Flask, jsonify, render_template_string, request

try:
    from PIL import Image, ImageFilter
except Exception:
    Image = None
    ImageFilter = None

try:
    from magic_hour import Client as MagicHourClient
except Exception:
    MagicHourClient = None

app = Flask(__name__)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    )
}

ERROR_KEYWORDS = (
    "game not available", "provider error", "under maintenance",
    "temporarily unavailable", "session expired", "launch error",
    "saglayici hatasi", "bakimda", "oyun bulunamadi", "geo blocked",
    "launch_url\":null", "launch_url\": null", "invalid_session",
    "maintenance_mode", "game_disabled",
)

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
    "kampanya": "kampanya", "promosyon": "promosyon", "bonusu": "bonusu",
    "destek": "destek",
}

LAST_AUDIT_SNAPSHOT = {}


class SerperPool:
    def __init__(self, env_vars=("SERPER_API_KEYS", "SERPER_API_KEY")):
        raw = ""
        for name in env_vars:
            val = (os.getenv(name) or "").strip()
            if val:
                raw = val
                break
        self.keys = [k.strip() for k in raw.split(",") if k.strip()]
        self.idx = 0
        self.lock = threading.Lock()

    @property
    def enabled(self):
        return len(self.keys) > 0

    @property
    def count(self):
        return len(self.keys)

    def search(self, query, num=5, timeout=10):
        if not self.keys:
            raise RuntimeError("Serper API key tanımlı değil.")
        total = len(self.keys)
        last_err = None
        for _ in range(total):
            with self.lock:
                key = self.keys[self.idx % total]
                self.idx = (self.idx + 1) % total
            try:
                r = requests.post(
                    "https://google.serper.dev/search",
                    headers={"X-API-KEY": key, "Content-Type": "application/json"},
                    json={"q": query, "num": num},
                    timeout=timeout,
                )
                if r.status_code in (401, 402, 403, 429):
                    last_err = RuntimeError(f"Serper HTTP {r.status_code}")
                    continue
                r.raise_for_status()
                return r.json()
            except Exception as exc:
                last_err = exc
        raise last_err or RuntimeError("Tüm Serper anahtarları başarısız.")


SERPER_POOL = SerperPool()

HTML_PAGE = r"""<!doctype html>
<html lang="tr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>M Control Tower — Denetim &amp; Prompt Motoru</title>
  <style>
    :root {
      --bg: #07090d; --panel: #10141c; --panel-2: #0b0e14; --border: #2a2416;
      --gold: #d4af37; --gold-soft: #f3d678; --text: #f5f2e8; --muted: #a4a9b3;
      --ok: #22c55e; --warn: #f59e0b; --bad: #ef4444;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0; padding: 24px; font-family: Inter, Arial, sans-serif;
      background: radial-gradient(circle at top, #171207 0%, var(--bg) 55%); color: var(--text);
    }
    .wrap {
      max-width: 1280px; margin: 0 auto; background: var(--panel);
      border: 1px solid rgba(212, 175, 55, 0.35); border-radius: 16px; padding: 24px;
      box-shadow: 0 20px 60px rgba(0, 0, 0, 0.55);
    }
    .top {
      display: flex; justify-content: space-between; align-items: center; gap: 16px;
      flex-wrap: wrap; padding-bottom: 18px; border-bottom: 1px solid var(--border); margin-bottom: 18px;
    }
    .brand { display: flex; align-items: center; gap: 14px; }
    .m-logo {
      width: 48px; height: 48px; border-radius: 12px; border: 1px solid var(--gold);
      background: linear-gradient(145deg, #1d1708, #0b0d12); display: grid; place-items: center; flex-shrink: 0;
    }
    h1 { margin: 0; font-size: 22px; color: var(--gold-soft); letter-spacing: 0.3px; }
    .sub { margin: 3px 0 0; color: var(--muted); font-size: 13px; }
    .badges { display: flex; gap: 8px; flex-wrap: wrap; }
    .badge {
      padding: 6px 12px; border-radius: 999px; font-size: 12px; font-weight: 700;
      background: #17130a; border: 1px solid rgba(212, 175, 55, 0.4); color: var(--gold-soft);
    }
    .inputs { display: grid; grid-template-columns: 1.4fr 1fr 160px; gap: 10px; margin-bottom: 12px; }
    @media (max-width: 900px) { .inputs { grid-template-columns: 1fr; } }
    input, select, textarea {
      width: 100%; padding: 11px 14px; border-radius: 10px; border: 1px solid #2e291b;
      background: var(--panel-2); color: var(--text); font-size: 14px; font-family: inherit;
    }
    textarea { min-height: 92px; resize: vertical; font-size: 12.5px; line-height: 1.5; color: var(--gold-soft); }
    input:focus, select:focus, textarea:focus { outline: none; border-color: var(--gold); }
    .actions { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 14px; }
    button { border: 0; border-radius: 10px; padding: 11px 18px; font-weight: 700; cursor: pointer; font-size: 14px; }
    .btn-gold { background: linear-gradient(135deg, #e5c158, #b88b1d); color: #090b0f; }
    .btn-ok { background: var(--ok); color: #062111; }
    .btn-ghost { background: #151922; color: var(--gold-soft); border: 1px solid rgba(212, 175, 55, 0.35); }
    .btn-mini { padding: 6px 10px; font-size: 12px; border-radius: 8px; margin-top: 4px; }
    .status { font-size: 13px; color: var(--gold-soft); min-height: 20px; margin-bottom: 14px; }
    .headline {
      background: linear-gradient(90deg, rgba(212,175,55,0.14), rgba(16,20,28,0.9));
      border: 1px solid rgba(212,175,55,0.45); border-radius: 12px; padding: 14px 16px;
      margin-bottom: 16px; font-size: 15px; line-height: 1.5;
    }
    .cards { display: grid; grid-template-columns: repeat(7, 1fr); gap: 10px; margin-bottom: 18px; }
    @media (max-width: 1150px) { .cards { grid-template-columns: repeat(2, 1fr); } }
    .card { background: var(--panel-2); border: 1px solid var(--border); border-radius: 12px; padding: 12px; }
    .card .k { font-size: 11.5px; color: var(--muted); }
    .card .v { font-size: 21px; font-weight: 800; margin-top: 4px; }
    .v-ok { color: var(--ok); } .v-warn { color: var(--gold-soft); } .v-bad { color: var(--bad); }
    .box {
      background: var(--panel-2); border: 1px solid rgba(212, 175, 55, 0.25);
      border-radius: 12px; padding: 15px; margin-bottom: 16px;
    }
    .box-h { font-weight: 700; color: var(--gold-soft); margin-bottom: 10px; font-size: 14px; }
    .studio-grid { display: grid; grid-template-columns: 310px 1fr; gap: 14px; align-items: start; }
    @media (max-width: 920px) { .studio-grid { grid-template-columns: 1fr; } }
    .dropzone {
      border: 1.5px dashed rgba(212, 175, 55, 0.55); border-radius: 12px; padding: 14px;
      background: #0d1119; text-align: center; cursor: pointer;
    }
    .dropzone.drag { border-color: var(--gold-soft); background: #17130a; }
    .dropzone img {
      width: 100%; max-height: 165px; object-fit: contain; border-radius: 8px;
      background: #06070a; margin-bottom: 8px; display: none;
    }
    .studio-controls { display: grid; gap: 10px; }
    .studio-row { display: grid; grid-template-columns: 1fr 1fr 160px; gap: 10px; }
    @media (max-width: 750px) { .studio-row { grid-template-columns: 1fr; } }
    .finding-list { display: grid; gap: 10px; }
    .finding { background: #101520; border-left: 4px solid var(--gold); border-radius: 8px; padding: 11px 13px; }
    .finding.crit { border-left-color: var(--bad); }
    .finding.info { border-left-color: var(--ok); }
    .finding-top { display: flex; justify-content: space-between; gap: 8px; font-weight: 700; font-size: 13.5px; }
    .finding-desc { font-size: 13px; margin-top: 4px; line-height: 1.45; }
    .finding-act { font-size: 12px; color: var(--gold-soft); margin-top: 4px; }
    .ev-grid, .icon-grid, .ad-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 14px; }
    .ev-card {
      background: #140c10; border: 1px solid rgba(239, 68, 68, 0.45);
      border-radius: 12px; overflow: hidden; display: flex; flex-direction: column;
    }
    .ev-thumb {
      width: 100%; height: 155px; background: #06070a; display: grid; place-items: center;
      overflow: hidden; border-bottom: 1px solid rgba(239, 68, 68, 0.25);
    }
    .ev-thumb img { width: 100%; height: 100%; object-fit: cover; }
    .ev-body { padding: 11px 12px; display: flex; flex-direction: column; gap: 6px; }
    .ev-title { font-weight: 700; font-size: 13.5px; color: #fecaca; }
    .ev-detail { font-size: 12px; color: var(--muted); line-height: 1.4; }
    .icon-card, .ad-card {
      background: #101520; border: 1px solid rgba(212, 175, 55, 0.35);
      border-radius: 12px; padding: 12px; display: flex; flex-direction: column; gap: 8px;
    }
    .icon-preview-row { display: grid; grid-template-columns: 84px 1fr; gap: 10px; align-items: center; }
    .icon-box {
      width: 84px; height: 84px; border-radius: 10px; background: #06070a;
      border: 1px solid rgba(212, 175, 55, 0.25); display: grid; place-items: center; overflow: hidden;
    }
    .icon-box img { max-width: 74px; max-height: 74px; object-fit: contain; }
    .pill {
      display: inline-block; font-size: 10.5px; font-weight: 700; padding: 2px 8px;
      border-radius: 999px; background: rgba(212,175,55,0.16); color: var(--gold-soft);
      border: 1px solid rgba(212,175,55,0.3);
    }
    .pill-bad { background: rgba(239,68,68,0.16); color: #fca5a5; border-color: rgba(239,68,68,0.4); }
    .ad-prompt {
      font-size: 11.5px; color: var(--gold-soft); background: #0b0e14;
      border: 1px dashed rgba(212,175,55,0.35); border-radius: 8px; padding: 8px;
    }
    .ad-src { font-size: 11px; color: var(--ok); }
    .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
    @media (max-width: 920px) { .grid { grid-template-columns: 1fr; } }
    pre {
      margin: 0; white-space: pre-wrap; word-break: break-word; font-size: 12.5px;
      line-height: 1.55; max-height: 360px; overflow: auto;
    }
  </style>
</head>
<body>
  <div class="wrap">
    <div class="top">
      <div class="brand">
        <div class="m-logo" aria-hidden="true">
          <svg width="28" height="28" viewBox="0 0 32 32" fill="none">
            <path d="M5 26V6L16 18L27 6V26H22.5V14.8L16 22L9.5 14.8V26H5Z" fill="#e5c158"/>
          </svg>
        </div>
        <div>
          <h1>M Control Tower — Denetim &amp; Prompt Motoru</h1>
          <p class="sub">Oyun açılış (×12), ad/görsel uyuşmazlığı (×8), bulanık/kırık görsel (×7), yazım hatası (×4) ve yazı-korumalı premium prompt.</p>
        </div>
      </div>
      <div class="badges">
        <div class="badge" id="diffBadge">Değişenler: İlk Tarama</div>
        <div class="badge" id="serperBadge">Serper: Hazır</div>
        <div class="badge" id="aiBadge">Özet: Sade Türkçe</div>
      </div>
    </div>

    <div class="inputs">
      <input id="siteUrl" value="site.com" placeholder="site.com">
      <input id="smsEndpoint" placeholder="SMS/OTP ucu (opsiyonel)">
      <input id="gameLimit" type="number" min="1" max="15" value="8">
    </div>

    <div class="actions">
      <button type="button" id="btnAudit" class="btn-gold">Denetimi Başlat</button>
      <button type="button" id="btnTsv" class="btn-ok">TSV Kopyala</button>
      <button type="button" id="btnNote" class="btn-ghost">Yönetici Notu Kopyala</button>
    </div>

    <div class="status" id="status"></div>
    <div class="headline" id="headlineBox">Afiş ve vitrin promptları mevcut yazılara, logolara ve site kimliğine dokunmadan yalnızca görsel kaliteyi yükseltir.</div>

    <div class="box">
      <div class="box-h">Görsel Yapıştır / Yükle — Dinamik Oto-Prompt Motoru (EN)</div>
      <div class="studio-grid">
        <div class="dropzone" id="dropZone">
          <img id="studioPreview" alt="Önizleme">
          <div id="dropLabel" style="font-size:13px;color:var(--gold-soft);font-weight:700">Ctrl+V Yapıştır, Sürükle veya Seç</div>
          <div style="font-size:11.5px;color:var(--muted);margin-top:4px" id="studioMeta">Oran ve renk tonu otomatik algılanır</div>
          <input id="studioFile" type="file" accept="image/*" style="display:none">
        </div>
        <div class="studio-controls">
          <div class="studio-row">
            <input id="studioTitle" placeholder="Konu / Başlık (örn: game1x veya Turnuva)">
            <select id="promptMode">
              <option value="banner_16_9">Kampanya Afişi (Yazı Korumalı 16:9)</option>
              <option value="mobile_9_16">Mobil Dikey Afiş (Yazı Korumalı 9:16)</option>
              <option value="vitrin_fix">Vitrin Revize (Kimlik Korumalı)</option>
              <option value="reimagine_img2img">Görsel Revize (Img2Img Premium)</option>
              <option value="icon_3d">3D İkon Yükseltme (Revize)</option>
              <option value="key_visual">Key Visual / Turnuva</option>
            </select>
            <select id="promptQuality">
              <option value="ultra">Ultra Premium</option>
              <option value="editorial">Editorial Clean</option>
              <option value="kinetic">High-Impact Kinetic</option>
            </select>
          </div>
          <textarea id="studioPrompt" placeholder="Görsel veya konu girdiğinde dış modele atılacak İngilizce prompt burada oluşur..."></textarea>
          <div class="ad-src" id="studioSrc"></div>
          <div style="display:flex;gap:8px;flex-wrap:wrap">
            <button type="button" id="btnRefreshPrompt" class="btn-ghost btn-mini">Prompt Yenile</button>
            <button type="button" id="btnCopyPrompt" class="btn-gold btn-mini">Promptu Kopyala</button>
            <button type="button" id="btnGenStudio" class="btn-ghost btn-mini">Örnek Görsel Üret</button>
          </div>
          <div id="studioResult"></div>
        </div>
      </div>
    </div>

    <div class="cards">
      <div class="card"><div class="k">Genel Puan</div><div class="v v-ok" id="cScore">-</div></div>
      <div class="card"><div class="k">Açılmayan Oyun (×12)</div><div class="v v-bad" id="cGameErr">-</div></div>
      <div class="card"><div class="k">Ad/Görsel Uyumsuz (×8)</div><div class="v v-bad" id="cMismatch">-</div></div>
      <div class="card"><div class="k">Bulanık/Kırık Görsel (×7)</div><div class="v v-bad" id="cBlurry">-</div></div>
      <div class="card"><div class="k">Yazım Hatası (×4)</div><div class="v v-warn" id="cTypos">-</div></div>
      <div class="card"><div class="k">Kırık Link/Buton</div><div class="v v-bad" id="cBroken">-</div></div>
      <div class="card"><div class="k">Saptanan İkon</div><div class="v v-warn" id="cIcons">-</div></div>
    </div>

    <div class="box">
      <div class="box-h">Bulgular &amp; Öncelikler</div>
      <div class="finding-list" id="findingsList"><div style="color:var(--muted);font-size:13px">Henüz tarama yapılmadı.</div></div>
    </div>

    <div class="box">
      <div class="box-h">Hatalı / Uyuşmayan Oyun &amp; Görsel Önizlemeleri</div>
      <div class="ev-grid" id="evidenceGrid"><span style="color:var(--muted);font-size:13px">Tarama sonrası hatalı kart önizlemeleri burada görünür.</span></div>
    </div>

    <div class="box">
      <div class="box-h">İkonlar &amp; Dış Modele Hazır Promptlar</div>
      <div class="icon-grid" id="iconGrid"><span style="color:var(--muted);font-size:13px">Tarama sonrası ikonlar burada listelenir.</span></div>
    </div>

    <div class="box">
      <div class="box-h">Afiş &amp; Vitrin Revize Kartları</div>
      <div class="ad-grid" id="adGrid"><span style="color:var(--muted);font-size:13px">Tarama sonrası kartlar burada listelenir.</span></div>
    </div>

    <div class="grid">
      <div class="box">
        <div class="box-h">Yönetici Notu (TR)</div>
        <pre id="managerNoteOut"></pre>
      </div>
      <div class="box">
        <div class="box-h">E-Tablolar (TSV)</div>
        <pre id="tsvOut"></pre>
      </div>
    </div>
  </div>

  <script>
    let lastManagerNote = "";
    let studioImageData = "";
    let studioAspectHint = "16:9";
    let studioToneHint = "obsidian-gold";

    function setStatus(msg) {
      const el = document.getElementById("status");
      if (el) el.textContent = msg;
    }

    function escapeHtml(s) {
      return String(s || "").replace(/[&<>"']/g, m => ({ "&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;" }[m]));
    }

    function copyTextSafe(txt, label) {
      if (!txt) return;
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(txt).catch(() => {});
      }
      setStatus(label || "Kopyalandı.");
    }

    function detectToneFromImage(img) {
      try {
        const c = document.createElement("canvas");
        c.width = 24; c.height = 24;
        const ctx = c.getContext("2d");
        ctx.drawImage(img, 0, 0, 24, 24);
        const data = ctx.getImageData(0, 0, 24, 24).data;
        let warm = 0, dark = 0, total = data.length / 4;
        for (let i = 0; i < data.length; i += 4) {
          const r = data[i], g = data[i + 1], b = data[i + 2];
          if (r + g + b < 110) dark++;
          if (r > g + 25 && g > b + 15) warm++;
        }
        if (dark / total > 0.45 && warm / total > 0.12) return "obsidian-gold";
        if (warm / total > 0.25) return "warm-amber-dark";
        return "dark-luxury-gold";
      } catch (_) {
        return "obsidian-gold";
      }
    }

    function onFileSelected(file) {
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => {
        studioImageData = reader.result;
        const img = document.getElementById("studioPreview");
        img.src = studioImageData;
        img.style.display = "block";
        document.getElementById("dropLabel").textContent = file.name || "Yapıştırılan Görsel";
        img.onload = () => {
          const w = img.naturalWidth || 1, h = img.naturalHeight || 1;
          studioAspectHint = h > w * 1.15 ? "9:16" : (w > h * 1.25 ? "16:9" : "1:1");
          studioToneHint = detectToneFromImage(img);
          document.getElementById("studioMeta").textContent = `${w}×${h} • ${studioAspectHint} • ${studioToneHint}`;
          const modeSel = document.getElementById("promptMode");
          if (studioAspectHint === "1:1") modeSel.value = "icon_3d";
          else if (studioAspectHint === "9:16") modeSel.value = "mobile_9_16";
          else modeSel.value = "banner_16_9";
          autoGeneratePrompt();
        };
      };
      reader.readAsDataURL(file);
    }

    async function autoGeneratePrompt() {
      const title = document.getElementById("studioTitle").value.trim() || "Campaign Asset";
      const mode = document.getElementById("promptMode").value;
      const quality = document.getElementById("promptQuality").value;
      const box = document.getElementById("studioPrompt");
      try {
        const res = await fetch("/api/auto-prompt", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ title, mode, quality, aspect_hint: studioAspectHint, tone_hint: studioToneHint })
        });
        const raw = await res.text();
        let d;
        try { d = JSON.parse(raw); } catch (_) { d = {}; }
        box.value = d.prompt || `Preserve all existing poster text and brand identity for '${title}', enhance only visual depth and lighting.`;
      } catch (_) {
        box.value = `Preserve all existing poster text and brand identity for '${title}', enhance only visual depth and lighting.`;
      }
    }

    async function generateStudioVariant() {
      const title = document.getElementById("studioTitle").value.trim() || "Studio Asset";
      const prompt = document.getElementById("studioPrompt").value.trim();
      const resBox = document.getElementById("studioResult");
      const srcEl = document.getElementById("studioSrc");
      if (!prompt) return;
      resBox.innerHTML = "<div class='ad-src'>Varyant üretiliyor...</div>";
      srcEl.textContent = "";
      try {
        const res = await fetch("/api/creative-variant", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ title, image_url: studioImageData, prompt })
        });
        const raw = await res.text();
        let d;
        try { d = JSON.parse(raw); } catch (_) {
          resBox.innerHTML = `<div class='ad-src'>Sunucu yanıtı okunamadı (HTTP ${res.status}).</div>`;
          return;
        }
        if (!res.ok || !d.image_data_or_url) {
          resBox.innerHTML = `<div class='ad-src'>${escapeHtml(d.note || d.error || "Üretilemedi.")}</div>`;
          return;
        }
        resBox.innerHTML = `<img src="${escapeHtml(d.image_data_or_url)}" alt="Varyant" style="width:100%;max-height:190px;object-fit:contain;background:#06070a;border-radius:8px;border:1px solid rgba(212,175,55,0.45)">`;
        if (d.source) srcEl.textContent = "Kaynak: " + d.source;
      } catch (e) {
        resBox.innerHTML = `<div class='ad-src'>Varyant isteği başarısız: ${escapeHtml(e)}</div>`;
      }
    }

    async function runAudit() {
      const btn = document.getElementById("btnAudit");
      const url = document.getElementById("siteUrl").value.trim();
      const sms_endpoint = document.getElementById("smsEndpoint").value.trim();
      const game_limit = parseInt(document.getElementById("gameLimit").value || "8", 10);
      if (!url) { setStatus("Site adresi gir."); return; }
      btn.disabled = true;
      setStatus("Oyun isimleri, bulanık görseller, açılışlar ve yazım hataları taranıyor...");
      try {
        const res = await fetch("/api/inspect", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ url, sms_endpoint, game_limit })
        });
        const raw = await res.text();
        let d;
        try { d = JSON.parse(raw); } catch (_) {
          setStatus(`Sunucu JSON döndürmedi (HTTP ${res.status}).`);
          return;
        }
        if (!res.ok) {
          setStatus("Hata: " + (d.error || `HTTP ${res.status}`));
          return;
        }

        document.getElementById("diffBadge").textContent = "Değişenler: " + (d.diff_summary || "İlk Tarama");
        document.getElementById("serperBadge").textContent = "Serper: " + (d.serper_status || "Hazır");
        document.getElementById("aiBadge").textContent = "Özet: " + (d.ai_mode || "Sade Türkçe");
        document.getElementById("headlineBox").textContent = d.headline || "";
        document.getElementById("cScore").textContent = (d.score ?? "-") + "/100";
        document.getElementById("cGameErr").textContent = (d.counts && d.counts.broken_games) ?? 0;
        document.getElementById("cMismatch").textContent = (d.counts && d.counts.mismatched_games) ?? 0;
        document.getElementById("cBlurry").textContent = (d.counts && d.counts.blurry_images) ?? 0;
        document.getElementById("cTypos").textContent = (d.counts && d.counts.typo_issues) ?? 0;
        document.getElementById("cBroken").textContent = (d.counts && d.counts.real_broken_links) ?? 0;
        document.getElementById("cIcons").textContent = (d.icons || []).length;

        document.getElementById("findingsList").innerHTML = (d.findings || []).map(f => `
          <div class="finding ${escapeHtml(f.level)}">
            <div class="finding-top"><span>${escapeHtml(f.title)}</span><span>${escapeHtml(f.tag)}</span></div>
            <div class="finding-desc">${escapeHtml(f.detail)}</div>
            <div class="finding-act">Yapılacak: ${escapeHtml(f.action)}</div>
          </div>
        `).join("");

        const evList = d.visual_evidence || [];
        const evGrid = document.getElementById("evidenceGrid");
        evGrid.innerHTML = "";
        if (!evList.length) {
          evGrid.innerHTML = "<span style='color:var(--muted);font-size:13px'>Hatalı görsel önizlemesi bulunamadı.</span>";
        } else {
          evList.forEach(ev => {
            const card = document.createElement("div");
            card.className = "ev-card";
            card.innerHTML = `
              <div class="ev-thumb">${ev.image_url ? `<img src="${escapeHtml(ev.image_url)}" alt="${escapeHtml(ev.title)}">` : `<span class="pill pill-bad">Görsel Yok</span>`}</div>
              <div class="ev-body">
                <span class="pill pill-bad">${escapeHtml(ev.category)}</span>
                <div class="ev-title">${escapeHtml(ev.title)}</div>
                <div class="ev-detail">${escapeHtml(ev.detail)}</div>
                ${ev.image_url ? `<button type="button" class="btn-ghost btn-mini js-to-studio">Stüdyoya Al</button>` : ""}
              </div>
            `;
            const btnSt = card.querySelector(".js-to-studio");
            if (btnSt) {
              btnSt.addEventListener("click", () => {
                document.getElementById("studioTitle").value = ev.title;
                document.getElementById("promptMode").value = "vitrin_fix";
                studioImageData = ev.image_url;
                const img = document.getElementById("studioPreview");
                img.src = ev.image_url;
                img.style.display = "block";
                autoGeneratePrompt();
                setStatus(`"${ev.title}" önizlemesi Stüdyoya alındı.`);
              });
            }
            evGrid.appendChild(card);
          });
        }

        const icons = d.icons || [];
        const iconGrid = document.getElementById("iconGrid");
        iconGrid.innerHTML = "";
        if (!icons.length) {
          iconGrid.innerHTML = "<span style='color:var(--muted);font-size:13px'>İkon bulunamadı.</span>";
        } else {
          icons.forEach(ic => {
            const card = document.createElement("div");
            card.className = "icon-card";
            card.innerHTML = `
              <div class="icon-preview-row">
                <div class="icon-box">${ic.image_url ? `<img src="${escapeHtml(ic.image_url)}" alt="${escapeHtml(ic.name)}">` : `<span class="pill">SVG</span>`}</div>
                <div>
                  <span class="pill">${escapeHtml(ic.source_type)}</span>
                  <div style="font-weight:700;font-size:13.5px;color:#f3d678;margin-top:4px">${escapeHtml(ic.name)}</div>
                </div>
              </div>
              <div class="ad-prompt">${escapeHtml(ic.icon_prompt)}</div>
              <div style="display:flex;gap:8px;flex-wrap:wrap">
                <button type="button" class="btn-ghost btn-mini js-load-icon">Stüdyoya Al</button>
                <button type="button" class="btn-gold btn-mini js-copy-icon">Promptu Kopyala</button>
              </div>
            `;
            card.querySelector(".js-load-icon").addEventListener("click", () => {
              document.getElementById("studioTitle").value = ic.name;
              document.getElementById("promptMode").value = "icon_3d";
              if (ic.image_url) {
                studioImageData = ic.image_url;
                const img = document.getElementById("studioPreview");
                img.src = ic.image_url;
                img.style.display = "block";
              }
              document.getElementById("studioPrompt").value = ic.icon_prompt;
              setStatus(`"${ic.name}" stüdyoya aktarıldı.`);
            });
            card.querySelector(".js-copy-icon").addEventListener("click", () => {
              copyTextSafe(ic.icon_prompt, "İngilizce ikon promptu kopyalandı.");
            });
            iconGrid.appendChild(card);
          });
        }

        const ads = d.creative_ideas || [];
        const adGrid = document.getElementById("adGrid");
        adGrid.innerHTML = "";
        if (!ads.length) {
          adGrid.innerHTML = "<span style='color:var(--muted);font-size:13px'>Revize kartı çıkmadı.</span>";
        } else {
          ads.forEach(ad => {
            const card = document.createElement("div");
            card.className = "ad-card";
            card.innerHTML = `
              <div style="display:flex;gap:6px;flex-wrap:wrap">
                <span class="pill">${escapeHtml(ad.segment)}</span>
                ${ad.issue_flag ? `<span class="pill pill-bad">${escapeHtml(ad.issue_flag)}</span>` : ""}
              </div>
              <div style="font-weight:700;font-size:13.5px;color:#f3d678">${escapeHtml(ad.title)}</div>
              <div class="ad-prompt">${escapeHtml(ad.prompt)}</div>
              <button type="button" class="btn-gold btn-mini js-copy-ad">Promptu Kopyala</button>
            `;
            card.querySelector(".js-copy-ad").addEventListener("click", () => {
              copyTextSafe(ad.prompt, "İngilizce afiş promptu kopyalandı.");
            });
            adGrid.appendChild(card);
          });
        }

        lastManagerNote = d.manager_note || "";
        document.getElementById("managerNoteOut").textContent = lastManagerNote;
        document.getElementById("tsvOut").textContent = d.tsv || "";
        setStatus(`Tamamlandı (${d.elapsed_sec ?? 0} sn).`);
      } catch (e) {
        setStatus("Bağlantı sorunu: " + e);
      } finally {
        btn.disabled = false;
      }
    }

    document.addEventListener("DOMContentLoaded", () => {
      document.getElementById("btnAudit").addEventListener("click", runAudit);
      document.getElementById("btnTsv").addEventListener("click", () => {
        copyTextSafe(document.getElementById("tsvOut").textContent.trim(), "TSV kopyalandı.");
      });
      document.getElementById("btnNote").addEventListener("click", () => {
        copyTextSafe(lastManagerNote, "Yönetici notu kopyalandı.");
      });
      document.getElementById("btnRefreshPrompt").addEventListener("click", autoGeneratePrompt);
      document.getElementById("btnCopyPrompt").addEventListener("click", () => {
        copyTextSafe(document.getElementById("studioPrompt").value.trim(), "İngilizce prompt kopyalandı.");
      });
      document.getElementById("btnGenStudio").addEventListener("click", generateStudioVariant);
      document.getElementById("promptMode").addEventListener("change", autoGeneratePrompt);
      document.getElementById("promptQuality").addEventListener("change", autoGeneratePrompt);

      const dz = document.getElementById("dropZone");
      const fileInput = document.getElementById("studioFile");
      dz.addEventListener("click", () => fileInput.click());
      fileInput.addEventListener("change", () => onFileSelected(fileInput.files[0]));
      window.addEventListener("paste", (e) => {
        const items = (e.clipboardData && e.clipboardData.items) || [];
        for (const it of items) {
          if (it.type && it.type.startsWith("image/")) { onFileSelected(it.getAsFile()); break; }
        }
      });
      ["dragenter", "dragover"].forEach(ev => dz.addEventListener(ev, e => { e.preventDefault(); dz.classList.add("drag"); }));
      ["dragleave", "drop"].forEach(ev => dz.addEventListener(ev, e => { e.preventDefault(); dz.classList.remove("drag"); }));
      dz.addEventListener("drop", e => {
        const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
        if (f && f.type.startsWith("image/")) onFileSelected(f);
      });
      setStatus("Hazır.");
    });
  </script>
</body>
</html>
"""


def normalize_stem(text):
    cleaned = re.sub(r"\.[a-z0-9]{2,5}$", "", (text or "").lower())
    cleaned = re.sub(r"[-_]+", " ", cleaned)
    cleaned = re.sub(r"\b[0-9a-f]{8,}\b", " ", cleaned)
    return cleaned


def compact_alnum(text):
    return re.sub(r"[^a-z0-9çğıöşü]+", "", normalize_stem(text))


def extract_numbers(text):
    return re.findall(r"\d+", (text or "").lower())


def extract_tokens(text):
    words = re.findall(r"[a-z0-9çğıöşü]+", normalize_stem(text))
    return {w for w in words if len(w) > 2 and w not in GENERIC_ICON_WORDS}


def is_suspicious_title(title):
    t = (title or "").strip()
    if not t or len(t) < 2 or re.fullmatch(r"[\d\W_]+", t):
        return True
    return any(k in t.lower() for k in ("undefined", "null", "nan", "lorem", "test title"))


def check_title_image_mismatch(title, img_url, img_alt=""):
    file_name = os.path.basename(urlparse(img_url or "").path)
    file_toks, title_toks = extract_tokens(file_name), extract_tokens(title)
    title_nums = extract_numbers(title)
    img_nums = extract_numbers(f"{file_name} {img_alt}")

    if ("'" in (img_alt or "") or "’" in (img_alt or "")) and ("'" not in title and "’" not in title):
        alt_comp = compact_alnum(img_alt)
        t_comp = compact_alnum(title)
        if alt_comp and t_comp and difflib.SequenceMatcher(None, alt_comp, t_comp).ratio() >= 0.8:
            return True, "İsim Yazımı / Kesme İşareti Farkı (×8)", f"'{title}' ile '{img_alt}' yazım farkı taşıyor.", 8

    t_comp, f_comp = compact_alnum(title), compact_alnum(file_name)
    if len(t_comp) >= 3 and len(f_comp) >= 3:
        if t_comp != f_comp and (t_comp.startswith(f_comp) or f_comp.startswith(t_comp) or t_comp in f_comp or f_comp in t_comp):
            diff_part = f_comp.replace(t_comp, "", 1) if t_comp in f_comp else t_comp.replace(f_comp, "", 1)
            return True, "Sonek / Versiyon Uyuşmazlığı (×8)", f"'{title}' ile '{file_name}' kök farkı: '{diff_part or '?'}'.", 8

    if title_nums and img_nums and title_nums != img_nums:
        return True, "Versiyon / Sayı Uyuşmazlığı (×8)", f"'{title}' ({','.join(title_nums)}) != '{file_name}' ({','.join(img_nums)})", 8

    if len(t_comp) >= 4 and len(f_comp) >= 3:
        ratio = difflib.SequenceMatcher(None, t_comp, f_comp).ratio()
        if (t_comp in f_comp or f_comp in t_comp) and t_comp != f_comp and ratio < 0.96:
            return True, "Ad-Görsel Eksik/Fazla Karakter (×8)", f"'{title}' ile '{file_name}' birebir aynı değil.", 8

    if file_toks and not file_toks.issubset(GENERIC_ICON_WORDS) and title_toks and not (title_toks & file_toks):
        return True, "Ad-Görsel Uyuşmazlığı (×5)", f"Kart '{title}', dosya '{file_name}'.", 5

    return False, "", "", 0


def probe_image_quality(img_url, timeout=3.0):
    if not img_url:
        return True, "görsel yok"
    try:
        r = requests.get(img_url, timeout=timeout, headers=HEADERS)
        if r.status_code >= 400 or not r.content:
            return True, f"görsel HTTP {r.status_code}"
        if Image is not None and ImageFilter is not None:
            im = Image.open(io.BytesIO(r.content)).convert("L")
            w, h = im.size
            if min(w, h) < 110:
                return True, f"düşük çözünürlük ({w}×{h})"
            ratio = max(w, h) / max(1, min(w, h))
            if ratio > 2.8:
                return True, f"oran/kırpma riski ({w}×{h})"
            small = im.resize((160, max(1, int(160 * h / max(1, w)))))
            edges = small.filter(ImageFilter.FIND_EDGES)
            hist = edges.histogram()
            total = sum(hist) or 1
            mean_edge = sum(i * c for i, c in enumerate(hist)) / total
            if mean_edge < 9.5:
                return True, f"bulanık görsel (keskinlik {mean_edge:.1f})"
        elif len(r.content) < 4500:
            return True, f"çok küçük görsel ({len(r.content)}B)"
        return False, "ok"
    except Exception:
        return False, "atlandı"


def scan_typos(soup):
    issues, seen = [], set()
    candidates = []
    for tag in soup.find_all(["title", "h1", "h2", "h3", "h4", "p", "li", "button", "a", "span", "label"])[:450]:
        txt = re.sub(r"\s+", " ", tag.get_text(" ", strip=True)).strip()
        if 2 <= len(txt) <= 220:
            candidates.append((tag.name, txt))
    for meta in soup.find_all("meta"):
        if (meta.get("name") or "").lower() == "description" and meta.get("content"):
            candidates.append(("meta", meta["content"].strip()))
    for el in soup.find_all(["img", "input"])[:120]:
        for attr in ("alt", "placeholder", "aria-label"):
            val = (el.get(attr) or "").strip()
            if len(val) >= 3:
                candidates.append((attr, val))

    for src_tag, txt in candidates:
        low = txt.lower()
        found_fixes = []
        if "\ufffd" in txt or re.search(r"[ÃÄÅ][A-Za-z0-9]", txt) or "â€" in txt:
            found_fixes.append("bozuk karakter (encoding)")
        if re.search(r"\s+[.,!?;:]", txt) or re.search(r" {2,}", txt):
            found_fixes.append("boşluk/noktalama")
        if re.search(r"\b([a-zçğıöşü]{2,})\s+\1\b", low):
            found_fixes.append("tekrarlanan kelime")
        for w in re.findall(r"[a-zçğıöşü]+", low):
            if w in TYPO_MAP and w != TYPO_MAP[w]:
                found_fixes.append(f"'{w}' -> '{TYPO_MAP[w]}'")
        if found_fixes:
            key = f"{txt[:45]}|{'|'.join(found_fixes[:2])}"
            if key not in seen:
                seen.add(key)
                issues.append((txt[:65], f"[{src_tag}] " + ", ".join(found_fixes[:3])))
        if len(issues) >= 30:
            break
    return issues


def build_prompt_en(title, mode="banner_16_9", quality="ultra", aspect_hint="16:9", tone_hint="obsidian-gold"):
    subject = re.sub(r"\s+", " ", (title or "campaign asset")).strip()
    q_map = {
        "ultra": "ultra-sharp photographic clarity, rich brushed 24k gold and dark bronze accents, controlled studio rim lighting, clean depth of field",
        "editorial": "refined luxury editorial lighting, balanced contrast, clean material texture, subtle ambient glow",
        "kinetic": "high-impact motion-grade visual polish, crisp specular highlights, clean dark-room separation",
    }
    q_text = q_map.get(quality, q_map["ultra"])
    text_lock = (
        "STRICT TEXT & IDENTITY LOCK: keep ALL existing poster text, headlines, badges, numbers, and logos 100% untouched, "
        "legible, uncropped, and in their original positions; DO NOT rewrite, translate, add, or remove any text; "
        f"preserve site identity and {tone_hint} color harmony without altering brand DNA"
    )
    neg = "NO altered text, NO extra words, NO gibberish letters, NO logo redesign, NO cropped edges, NO blur, NO watermark"

    if mode == "icon_3d":
        return f"Subject: 3D UI icon polish for '{subject}' keeping existing silhouette and any existing emblem intact. Visuals: {q_text}, {tone_hint} palette. Framing: centered {aspect_hint}. {text_lock}. Negative: {neg}."
    if mode == "reimagine_img2img":
        return f"Subject: faithful img2img visual enhancement for '{subject}'. Visuals: {q_text}, {tone_hint} palette. Framing: {aspect_hint}. {text_lock}. Negative: {neg}."
    if mode == "mobile_9_16":
        return f"Subject: vertical mobile poster visual upgrade for '{subject}' focusing strictly on artwork, lighting, and background polish. Framing: 9:16 portrait. Visuals: {q_text}. {text_lock}. Negative: {neg}."
    if mode == "vitrin_fix":
        return f"Subject: clean showcase card visual restoration for '{subject}' with crisp artwork and accurate version framing. Framing: {aspect_hint}. Visuals: {q_text}. {text_lock}. Negative: {neg}."
    if mode == "key_visual":
        return f"Subject: flagship key visual lighting and material upgrade for '{subject}'. Framing: {aspect_hint}. Visuals: {q_text}. {text_lock}. Negative: {neg}."
    return f"Subject: wide promotional poster visual upgrade for '{subject}' focusing strictly on background depth, subject sharpness, and premium lighting. Framing: 16:9 widescreen. Visuals: {q_text}. {text_lock}. Negative: {neg}."


def extract_site_icons(soup, base_url):
    icons, seen = [], set()
    for img in soup.find_all("img")[:120]:
        src = (img.get("src") or img.get("data-src") or img.get("data-lazy-src") or "").strip()
        if not src or src.startswith("data:image/gif"):
            continue
        full = urljoin(base_url, src)
        low_path = urlparse(full).path.lower()
        cls_blob = " ".join(img.get("class") or []).lower()
        alt = (img.get("alt") or img.get("title") or "").strip()
        if not (any(k in low_path for k in ("icon", "ico", "svg", "nav", "menu", "tab", "badge", "logo"))
                or any(k in cls_blob for k in ("icon", "ico", "nav", "menu", "badge"))):
            continue
        if full in seen:
            continue
        seen.add(full)
        name = alt or os.path.basename(low_path) or "Site Icon"
        icons.append({"name": name[:50], "source_type": "IMG", "image_url": full, "icon_prompt": build_prompt_en(name, "icon_3d", "ultra", "1:1")})
        if len(icons) >= 12:
            return icons
    for svg in soup.find_all("svg")[:30]:
        aria = (svg.get("aria-label") or " ".join(svg.get("class") or []) or "SVG Icon").strip()
        key = f"svg:{aria[:30]}"
        if key in seen:
            continue
        seen.add(key)
        icons.append({"name": aria[:50], "source_type": "SVG", "image_url": "", "icon_prompt": build_prompt_en(aria, "icon_3d", "ultra", "1:1")})
        if len(icons) >= 12:
            break
    return icons


def classify_card_kind(title, img_url):
    low = (title or "").lower()
    file_low = os.path.basename(urlparse(img_url or "").path).lower()
    if low in NAV_WORDS or any(w in low for w in BANNER_WORDS) or any(k in file_low for k in ("banner", "promo", "cekilis", "yilbasi", "slider")):
        return "banner"
    return "game"


def detect_segment(title, kind):
    low = (title or "").lower()
    if any(w in low for w in ("sms", "güvenli", "giriş", "vip")):
        return "Güven & Giriş"
    if any(w in low for w in ("turnuva", "çekiliş", "yarışma", "ödül")):
        return "Turnuva / Bilet"
    if any(w in low for w in ("bonus", "kripto", "qr", "yatırım")):
        return "Yatırım / Bonus"
    return "Kampanya Vitrin" if kind == "banner" else "Oyun Kartı"


def probe_url(u, timeout=3.0):
    try:
        r = requests.head(u, timeout=timeout, allow_redirects=True, headers=HEADERS)
        if r.status_code in (403, 405) or r.status_code >= 400:
            r = requests.get(u, timeout=timeout + 1, allow_redirects=True, stream=True, headers=HEADERS)
        return r.status_code
    except Exception:
        return 0


def probe_game_launch(game_url, timeout=4.5):
    try:
        r = requests.get(game_url, timeout=timeout, allow_redirects=True, headers=HEADERS)
        if r.status_code >= 400:
            return False, f"HTTP {r.status_code}"
        raw_body = r.text or ""
        if len(raw_body.strip()) < 40:
            return False, "boş açılış yanıtı"
        body = raw_body[:15000].lower()
        for kw in ERROR_KEYWORDS:
            if kw in body:
                return False, f"hata sinyali: {kw}"
        soup = BeautifulSoup(raw_body, "html.parser")
        iframe = soup.find("iframe", src=True)
        if iframe:
            isrc = iframe["src"].strip()
            if not isrc or isrc.startswith("about:blank"):
                return False, "boş oyun iframe"
            icode = probe_url(urljoin(r.url, isrc), timeout=3.0)
            if icode == 0 or icode >= 400:
                return False, f"iframe HTTP {icode}"
        return True, "ok"
    except Exception:
        return False, "açılış zaman aşımı"


def classify_link(el, base_url):
    label = re.sub(r"\s+", " ", el.get_text(" ", strip=True))[:45] or (el.get("aria-label") or "").strip() or "Buton"
    href = (el.get("href") or "").strip()
    if el.name == "button":
        if el.has_attr("disabled") or el.get("aria-disabled") == "true":
            return "broken", label, "pasif buton", None
        return "ok", label, "aktif", None
    if not href or href in ("#", "javascript:void(0)", "javascript:;"):
        return "spa", label, "JS menü", None
    if href.startswith(("mailto:", "tel:")):
        return "ok", label, href, None
    return "probe", label, urljoin(base_url, href), urljoin(base_url, href)


def check_sms(soup, html_text, base_url, custom_endpoint):
    target = (custom_endpoint or "").strip()
    if not target:
        for f in soup.find_all("form"):
            act = (f.get("action") or "").strip()
            blob = (act + " " + f.get_text(" ", strip=True)).lower()
            if any(k in blob for k in ("sms", "otp", "phone", "telefon", "verify")):
                target = urljoin(base_url, act) if act else ""
                break
    if not target:
        m = re.search(r"""["'](/[^"']*(?:sms|otp|verify-phone|send-code)[^"']*)["']""", html_text, re.I)
        if m:
            target = urljoin(base_url, m.group(1))
    if not target:
        return "KONTROL EDİLEMEDİ", "SMS ucu bulunamadı."
    code = probe_url(target, timeout=3.0)
    return ("UÇ AÇIK", "Yanıt veriyor.") if code in (200, 204, 400, 401, 403, 405, 422) else ("DİKKAT", f"Kod {code}")


def build_human_summary(payload, findings):
    prompt_txt = "\n".join(f"- {f['title']}: {f['detail']}" for f in findings[:6])
    sys_msg = "Türkçe 3 kısa maddeyle özetle:\n" + prompt_txt
    gem_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if gem_key:
        gem_model = (os.environ.get("GEMINI_MODEL") or "gemini-2.5-flash").strip()
        try:
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{quote(gem_model, safe='')}:generateContent",
                headers={"x-goog-api-key": gem_key, "Content-Type": "application/json"},
                json={"contents": [{"parts": [{"text": sys_msg}]}]},
                timeout=8,
            )
            r.raise_for_status()
            parts = (((r.json().get("candidates") or [{}])[0].get("content") or {}).get("parts") or [])
            txt = " ".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
            if txt:
                return f"Gemini ({gem_model})", txt
        except Exception:
            pass
    return "Sade Türkçe", f"Puan: {payload['score']}/100 | Oyun: {payload['counts']['broken_games']} | Eşleşme: {payload['counts']['mismatched_games']} | Bulanık: {payload['counts']['blurry_images']} | Yazım: {payload['counts']['typo_issues']}"


def _generate_with_magic_hour_sdk(title, prompt):
    mh_token = os.getenv("MAGIC_HOUR_API_KEY", "").strip()
    if not mh_token or MagicHourClient is None:
        return ""
    model = (os.getenv("MAGICHOUR_IMAGE_MODEL") or "z-image-turbo").strip()
    resolution = (os.getenv("MAGICHOUR_RESOLUTION") or "640px").strip()
    with tempfile.TemporaryDirectory() as tmpdir:
        client = MagicHourClient(token=mh_token)
        res = client.v1.ai_image_generator.generate(
            image_count=1, style={"prompt": prompt, "tool": "general"}, aspect_ratio="1:1",
            model=model, name=(title or "Asset")[:80], resolution=resolution,
            wait_for_completion=True, download_outputs=True, download_directory=tmpdir,
        )
        files = []
        for ext in ("*.png", "*.jpg", "*.jpeg", "*.webp"):
            files.extend(glob.glob(os.path.join(tmpdir, ext)))
        if files:
            chosen = files[0]
            ext = os.path.splitext(chosen)[1].lower().lstrip(".") or "png"
            mime = "image/jpeg" if ext == "jpg" else f"image/{ext}"
            with open(chosen, "rb") as fh:
                return f"data:{mime};base64,{base64.b64encode(fh.read()).decode('ascii')}"
        for attr in ("image_url", "output_url", "url"):
            val = getattr(res, attr, None)
            if isinstance(val, str) and val.startswith(("http://", "https://")):
                return val
    return ""


def _generate_with_pollinations(prompt):
    poll_key = (os.environ.get("POLLINATIONS_API_KEY") or os.environ.get("POLLINATIONS_KEY") or "").strip()
    poll_model = (os.environ.get("POLLINATIONS_IMAGE_MODEL") or "flux").strip()
    encoded = quote(prompt, safe="")
    if poll_key:
        try:
            r = requests.get(f"https://gen.pollinations.ai/image/{encoded}", params={"model": poll_model, "width": 768, "height": 768, "nologo": "true"}, headers={"Authorization": f"Bearer {poll_key}", **HEADERS}, timeout=25)
            if r.ok and "image/" in (r.headers.get("Content-Type") or "").lower() and len(r.content) > 512:
                return f"data:{r.headers.get('Content-Type')};base64,{base64.b64encode(r.content).decode('ascii')}", f"Pollinations ({poll_model})"
        except Exception:
            pass
    try:
        r = requests.get(f"https://image.pollinations.ai/prompt/{encoded}", params={"width": 768, "height": 768, "nologo": "true"}, headers=HEADERS, timeout=25)
        if r.ok and "image/" in (r.headers.get("Content-Type") or "").lower() and len(r.content) > 512:
            return f"data:{r.headers.get('Content-Type')};base64,{base64.b64encode(r.content).decode('ascii')}", "Pollinations Classic"
    except Exception:
        pass
    return "", ""


def compute_diff(host, current_cards, current_broken_games):
    project_key = re.sub(r"\d+", "", (host or "").lower()) or host
    prev = LAST_AUDIT_SNAPSHOT.get(project_key)
    curr_sig = {
        "cards": {hashlib.sha1(f"{t}|{img}".encode("utf-8")).hexdigest() for t, img in current_cards},
        "broken_games": set(current_broken_games),
    }
    LAST_AUDIT_SNAPSHOT[project_key] = curr_sig
    if not prev:
        return "İlk Tarama"
    new_cards = len(curr_sig["cards"] - prev["cards"])
    new_broken = len(curr_sig["broken_games"] - prev["broken_games"])
    parts = []
    if new_cards:
        parts.append(f"{new_cards} kart")
    if new_broken:
        parts.append(f"{new_broken} oyun")
    return " | ".join(parts) if parts else "Değişiklik Yok"


@app.errorhandler(Exception)
def handle_any_error(err):
    last_frame = traceback.format_exc().strip().splitlines()[-1] if traceback.format_exc() else ""
    return jsonify({"error": f"Sunucu hatası: {str(err)[:140]} ({last_frame[:100]})"}), 500


@app.route("/")
def home():
    return render_template_string(HTML_PAGE)


@app.route("/api/auto-prompt", methods=["POST"])
def api_auto_prompt():
    body = request.get_json(silent=True) or {}
    return jsonify({
        "prompt": build_prompt_en(
            title=body.get("title") or "Campaign Asset",
            mode=body.get("mode") or "banner_16_9",
            quality=body.get("quality") or "ultra",
            aspect_hint=body.get("aspect_hint") or "16:9",
            tone_hint=body.get("tone_hint") or "obsidian-gold",
        )
    })


@app.route("/api/creative-variant", methods=["POST"])
def api_creative_variant():
    body = request.get_json(silent=True) or {}
    title = (body.get("title") or "Asset").strip()
    prompt = (body.get("prompt") or "").strip()
    if not prompt:
        return jsonify({"error": "Prompt eksik."}), 400
    try:
        mh_img = _generate_with_magic_hour_sdk(title, prompt)
        if mh_img:
            return jsonify({"image_data_or_url": mh_img, "source": "Magic Hour SDK"})
    except Exception:
        pass
    poll_img, poll_src = _generate_with_pollinations(prompt)
    if poll_img:
        return jsonify({"image_data_or_url": poll_img, "source": poll_src})
    return jsonify({"note": "Görsel üretilemedi; İngilizce prompt hazır."})


@app.route("/api/inspect", methods=["POST"])
def api_inspect():
    started = time.monotonic()
    max_seconds = 25.0
    body = request.get_json(silent=True) or {}
    raw_url = (body.get("url") or "").strip()
    sms_ep = (body.get("sms_endpoint") or "").strip()
    try:
        game_limit = max(1, min(15, int(body.get("game_limit") or 8)))
    except Exception:
        game_limit = 8
    if not raw_url:
        return jsonify({"error": "Site adresi gir."}), 400
    if not raw_url.startswith(("http://", "https://")):
        raw_url = "https://" + raw_url
    try:
        page = requests.get(raw_url, timeout=7, headers=HEADERS)
        page.raise_for_status()
    except Exception as e:
        return jsonify({"error": f"Siteye ulaşılamıyor ({str(e)[:90]})."}), 400

    soup = BeautifulSoup(page.text or "", "html.parser")
    icons = extract_site_icons(soup, page.url)
    typo_issues = scan_typos(soup)

    real_broken_links, spa_buttons, link_targets, seen_links = [], [], [], set()
    for el in soup.find_all(["a", "button"])[:140]:
        kind, label, detail, full = classify_link(el, page.url)
        if kind == "broken":
            real_broken_links.append((label, detail))
        elif kind == "spa":
            spa_buttons.append((label, detail))
        elif kind == "probe" and full and full not in seen_links and len(link_targets) < 16:
            seen_links.add(full)
            link_targets.append((label, full))

    if link_targets and (time.monotonic() - started) < max_seconds - 10:
        try:
            with ThreadPoolExecutor(max_workers=6) as ex:
                fut_map = {ex.submit(probe_url, u): lbl for lbl, u in link_targets}
                for fut in as_completed(fut_map, timeout=5):
                    try:
                        code = fut.result(timeout=1)
                        if code == 0 or code >= 400:
                            real_broken_links.append((fut_map[fut], f"HTTP {code}"))
                    except Exception:
                        pass
        except Exception:
            pass

    review_cards, blurry_images, broken_games, creative_ideas = [], [], [], []
    visual_evidence = []
    seen_evidence = set()
    provider_stats = defaultdict(lambda: {"total": 0, "failed": 0})
    seen_games, card_records, game_targets = set(), [], []
    mismatch_penalty_total = 0

    for card in soup.select("[class*='game'], [class*='slot'], [data-game], [data-provider], article, .card")[:120]:
        img = card.find("img")
        link = card.find("a", href=True)
        if not img and not link:
            continue
        img_alt = ((img.get("alt") or img.get("title") or "") if img else "").strip()
        title = (card.get("data-game-name") or card.get("data-title") or img_alt or re.sub(r"\s+", " ", card.get_text(" ", strip=True))[:55]).strip()
        if not title or len(title) < 2 or title in seen_games:
            continue
        seen_games.add(title)
        provider = (card.get("data-provider") or "Belirtilmemiş").strip()
        provider_stats[provider]["total"] += 1
        src = (img.get("src") or img.get("data-src") or "") if img else ""
        full_img = urljoin(page.url, src) if (src and not src.startswith("data:image/gif")) else ""
        g_url = urljoin(page.url, link["href"].strip()) if link else ""
        if not g_url.startswith(("http://", "https://")):
            g_url = ""
        card_records.append((title, img_alt, provider, full_img, g_url))

    img_probes = []
    for title, img_alt, provider, full_img, g_url in card_records:
        kind = classify_card_kind(title, full_img)
        issue_flag, mismatch = "", False
        if kind == "game" and is_suspicious_title(title):
            issue_flag, mismatch = "Hatalı Oyun Adı (×8)", True
            mismatch_penalty_total += 8
            review_cards.append((title, "Başlık bozuk/boş"))
            key = f"mis|{title}"
            if key not in seen_evidence and len(visual_evidence) < 12:
                seen_evidence.add(key)
                visual_evidence.append({"title": title, "category": "Ad/Görsel (×8)", "detail": "Başlık bozuk/boş", "image_url": full_img})
        if kind == "game" and full_img:
            is_mis, mis_flag, mis_detail, mis_weight = check_title_image_mismatch(title, full_img, img_alt)
            if is_mis:
                issue_flag, mismatch = mis_flag, True
                mismatch_penalty_total += mis_weight
                review_cards.append((title, mis_detail))
                key = f"mis|{title}"
                if key not in seen_evidence and len(visual_evidence) < 12:
                    seen_evidence.add(key)
                    visual_evidence.append({"title": title, "category": mis_flag, "detail": mis_detail, "image_url": full_img})
            if len(img_probes) < 24:
                img_probes.append((title, full_img))
        if (kind == "banner" or mismatch) and len(creative_ideas) < 8:
            mode = "vitrin_fix" if mismatch else "banner_16_9"
            creative_ideas.append({
                "title": title, "segment": detect_segment(title, kind),
                "issue_flag": issue_flag, "prompt": build_prompt_en(title, mode, "ultra", "16:9"),
            })
        if g_url and kind == "game" and len(game_targets) < game_limit:
            game_targets.append((title, provider, g_url, full_img))

    if img_probes and (time.monotonic() - started) < max_seconds - 7:
        try:
            with ThreadPoolExecutor(max_workers=6) as ex:
                futs = {ex.submit(probe_image_quality, u): (t, u) for t, u in img_probes}
                for fut in as_completed(futs, timeout=5):
                    t, u = futs[fut]
                    try:
                        bad_img, reason = fut.result(timeout=1)
                        if bad_img:
                            blurry_images.append((t, reason))
                            key = f"img|{t}"
                            if key not in seen_evidence and len(visual_evidence) < 12:
                                seen_evidence.add(key)
                                visual_evidence.append({"title": t, "category": "Görsel Kalite (×7)", "detail": reason, "image_url": u})
                    except Exception:
                        pass
        except Exception:
            pass

    if game_targets and (time.monotonic() - started) < max_seconds - 4:
        try:
            with ThreadPoolExecutor(max_workers=5) as ex:
                futs = {ex.submit(probe_game_launch, u): (t, p, img_u) for t, p, u, img_u in game_targets}
                for fut in as_completed(futs, timeout=8):
                    t, p, img_u = futs[fut]
                    try:
                        ok, reason = fut.result(timeout=1)
                        if not ok:
                            broken_games.append((t, p, reason))
                            provider_stats[p]["failed"] += 1
                            key = f"err|{t}"
                            if key not in seen_evidence and len(visual_evidence) < 12:
                                seen_evidence.add(key)
                                visual_evidence.append({"title": t, "category": "Oyun Açılış (×12)", "detail": f"{reason} ({p})", "image_url": img_u})
                    except Exception:
                        pass
        except Exception:
            pass

    host = urlparse(page.url).netloc
    diff_summary = compute_diff(host, [(r[0], r[3]) for r in card_records], [g for g, _, _ in broken_games])
    sms_short, sms_detail = check_sms(soup, page.text or "", page.url, sms_ep)

    serper_status = f"Havuz ({SERPER_POOL.count} key)" if SERPER_POOL.enabled else "Pasif"
    if SERPER_POOL.enabled and not broken_games and (time.monotonic() - started) < max_seconds - 3:
        try:
            SERPER_POOL.search(f"{host} status OR maintenance", num=2, timeout=4)
            serper_status = f"Aktif ({SERPER_POOL.count} key)"
        except Exception:
            serper_status = "Hata/Kota"

    weighted_penalty = (
        len(broken_games) * 12
        + mismatch_penalty_total
        + len(blurry_images) * 7
        + len(typo_issues) * 4
        + len(real_broken_links) * 6
    )
    score = max(0, 100 - min(96, weighted_penalty))

    findings = []
    if broken_games:
        hot_providers = [f"{p} ({st['failed']}/{st['total']})" for p, st in provider_stats.items() if st["failed"] >= 2]
        prov_note = f" | Sağlayıcı alarmı: {', '.join(hot_providers[:3])}" if hot_providers else ""
        findings.append({
            "level": "crit", "tag": "Oyun Açılış (×12)",
            "title": f"{len(broken_games)} oyunda açılış/launch hatası",
            "detail": ", ".join(f"{g} [{r}]" for g, _, r in broken_games[:5]) + prov_note,
            "action": "Sağlayıcı durumunu, iframe kaynağını ve yedek masayı kontrol et.",
        })
    if review_cards:
        findings.append({
            "level": "crit", "tag": "Ad/Görsel (×8)",
            "title": f"{len(review_cards)} oyunda isim/sonek/görsel uyuşmazlığı",
            "detail": ", ".join(f"{g}: {d}" for g, d in review_cards[:4]),
            "action": "Başlıktaki ek/kesme işareti/versiyonu ve görseli eşitle.",
        })
    if blurry_images:
        findings.append({
            "level": "crit", "tag": "Görsel Kalite (×7)",
            "title": f"{len(blurry_images)} oyunda bulanık/düşük/kırpık görsel",
            "detail": "; ".join(f"{g} [{r}]" for g, r in blurry_images[:5]),
            "action": "Yüksek çözünürlüklü, keskin ve taşmasız kart görseli yükle.",
        })
    if typo_issues:
        findings.append({
            "level": "crit", "tag": "Yazım (×4)",
            "title": f"{len(typo_issues)} yazım/karakter/imla hatası",
            "detail": "; ".join(f"{t} → {fix}" for t, fix in typo_issues[:4]),
            "action": "Başlık, meta, alt ve buton metinlerindeki imla/encoding hatalarını düzelt.",
        })
    if real_broken_links:
        findings.append({
            "level": "crit", "tag": "Link/Buton",
            "title": f"{len(real_broken_links)} kırık link/buton",
            "detail": ", ".join(x[0] for x in real_broken_links[:5]),
            "action": "Pasif butonları veya hatalı yönlendirmeleri düzelt.",
        })
    findings.append({"level": "info", "tag": "SMS", "title": f"SMS: {sms_short}", "detail": sms_detail, "action": "Test numarasıyla doğrula."})

    counts = {
        "real_broken_links": len(real_broken_links), "spa_buttons": len(spa_buttons),
        "mismatched_games": len(review_cards), "blurry_images": len(blurry_images),
        "broken_games": len(broken_games), "typo_issues": len(typo_issues),
    }
    tsv_rows = ["Önem\tAlan\tBaşlık\tDetay\tPrompt"]
    for g, p, r in broken_games[:25]:
        tsv_rows.append(f"Kritik (×12)\tOyun Açılış\t{g}\t{r} ({p})\tSağlayıcı/iframe kontrol et")
    for g, d in review_cards[:25]:
        tsv_rows.append(f"Yüksek (×8)\tAd/Görsel\t{g}\t{d}\tBaşlık ve görsel versiyonunu eşitle")
    for g, r in blurry_images[:25]:
        tsv_rows.append(f"Yüksek (×7)\tGörsel Kalite\t{g}\t{r}\t{build_prompt_en(g, 'vitrin_fix', 'ultra', '1:1')}")
    for t, fix in typo_issues[:30]:
        tsv_rows.append(f"Yüksek (×4)\tYazım\t{t}\t{fix}\tİmla ve karakter düzeltmesi yap")
    for lbl, det in real_broken_links[:25]:
        tsv_rows.append(f"Yüksek\tLink/Buton\t{lbl}\t{det}\tYönlendirmeyi düzelt")
    for ic in icons:
        tsv_rows.append(f"İkon\t{ic['source_type']}\t{ic['name']}\tEN Prompt\t{ic['icon_prompt']}")
    for ad in creative_ideas:
        tsv_rows.append(f"Revize\t{ad['segment']}\t{ad['title']}\t{ad['issue_flag'] or 'OK'}\t{ad['prompt']}")

    payload = {
        "url": page.url, "score": score, "counts": counts, "icons": icons,
        "visual_evidence": visual_evidence, "serper_status": serper_status,
        "diff_summary": diff_summary, "findings": findings, "creative_ideas": creative_ideas,
        "headline": f"{host} — Puan: {score}/100 | Oyun (×12): {len(broken_games)} | Eşleşme (×8): {len(review_cards)} | Bulanık (×7): {len(blurry_images)} | Yazım (×4): {len(typo_issues)}",
        "manager_note": f"{host} | Puan {score}/100 | Oyun {len(broken_games)} | Eşleşme {len(review_cards)} | Bulanık {len(blurry_images)} | Yazım {len(typo_issues)} | SMS {sms_short}",
        "tsv": "\n".join(tsv_rows), "elapsed_sec": round(time.monotonic() - started, 2),
    }
    ai_mode, ai_summary = build_human_summary(payload, findings)
    payload["ai_mode"], payload["ai_summary"] = ai_mode, ai_summary
    return jsonify(payload)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
