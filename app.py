import base64
import difflib
import glob
import hashlib
import os
import re
import tempfile
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import quote, urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from flask import Flask, jsonify, render_template_string, request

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
    "game not available",
    "provider error",
    "under maintenance",
    "temporarily unavailable",
    "session expired",
    "launch error",
    "saglayici hatasi",
    "bakimda",
    "oyun bulunamadi",
    "geo blocked",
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

LAST_AUDIT_SNAPSHOT = {}

HTML_PAGE = """<!doctype html>
<html lang="tr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>M Control Tower — Sade Denetim &amp; Kreatif Afiş Koçu</title>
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
    .inputs { display: grid; grid-template-columns: 1.4fr 1fr 180px; gap: 10px; margin-bottom: 12px; }
    @media (max-width: 900px) { .inputs { grid-template-columns: 1fr; } }
    input {
      width: 100%; padding: 12px 14px; border-radius: 10px; border: 1px solid #2e291b;
      background: var(--panel-2); color: var(--text); font-size: 14px;
    }
    input:focus { outline: none; border-color: var(--gold); }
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
      margin-bottom: 16px; font-size: 15px; line-height: 1.5; color: var(--text);
    }
    .cards { display: grid; grid-template-columns: repeat(6, 1fr); gap: 10px; margin-bottom: 18px; }
    @media (max-width: 1050px) { .cards { grid-template-columns: repeat(2, 1fr); } }
    .card { background: var(--panel-2); border: 1px solid var(--border); border-radius: 12px; padding: 12px; }
    .card .k { font-size: 11.5px; color: var(--muted); }
    .card .v { font-size: 21px; font-weight: 800; margin-top: 4px; }
    .v-ok { color: var(--ok); } .v-warn { color: var(--gold-soft); } .v-bad { color: var(--bad); }
    .box {
      background: var(--panel-2); border: 1px solid rgba(212, 175, 55, 0.25);
      border-radius: 12px; padding: 15px; margin-bottom: 16px;
    }
    .box-h { font-weight: 700; color: var(--gold-soft); margin-bottom: 10px; font-size: 14px; }
    .finding-list { display: grid; gap: 10px; }
    .finding { background: #101520; border-left: 4px solid var(--gold); border-radius: 8px; padding: 11px 13px; }
    .finding.crit { border-left-color: var(--bad); }
    .finding.info { border-left-color: var(--ok); }
    .finding-top { display: flex; justify-content: space-between; gap: 8px; font-weight: 700; font-size: 13.5px; }
    .finding-desc { font-size: 13px; color: var(--text); margin-top: 4px; line-height: 1.45; }
    .finding-act { font-size: 12px; color: var(--gold-soft); margin-top: 4px; }
    .ss-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(270px, 1fr)); gap: 12px; }
    .ss-card { background: #101520; border: 1px solid rgba(212, 175, 55, 0.45); border-radius: 12px; padding: 10px; }
    .ss-card img { width: 100%; height: 145px; object-fit: cover; border-radius: 8px; background: #06070a; }
    .ss-tag {
      display: inline-block; font-size: 11px; font-weight: 700; padding: 2px 8px;
      border-radius: 999px; background: rgba(212,175,55,0.18); color: var(--gold-soft); margin-top: 8px;
    }
    .ad-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(330px, 1fr)); gap: 14px; }
    .ad-card {
      background: #101520; border: 1px solid rgba(212,175,55,0.35);
      border-radius: 12px; padding: 12px; display: flex; flex-direction: column; gap: 8px;
    }
    .ad-meta { display: flex; gap: 6px; flex-wrap: wrap; }
    .pill {
      font-size: 10.5px; font-weight: 700; padding: 2px 8px; border-radius: 999px;
      background: rgba(212,175,55,0.15); color: var(--gold-soft); border: 1px solid rgba(212,175,55,0.3);
    }
    .pill-bad { background: rgba(239,68,68,0.16); color: #fca5a5; border-color: rgba(239,68,68,0.4); }
    .ad-imgs { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
    .ad-imgs img, .ad-placeholder {
      width: 100%; height: 120px; object-fit: cover; border-radius: 8px;
      background: #06070a; border: 1px solid rgba(212,175,55,0.2);
    }
    .ad-placeholder { display: grid; place-items: center; font-size: 11.5px; color: var(--muted); padding: 8px; text-align: center; }
    .ad-ideas { margin: 0; padding-left: 18px; font-size: 12.5px; color: var(--text); line-height: 1.45; }
    .ad-prompt {
      font-size: 11.5px; color: var(--gold-soft); background: #0b0e14;
      border: 1px dashed rgba(212,175,55,0.35); border-radius: 8px; padding: 8px;
    }
    .ad-src { font-size: 11px; color: var(--ok); }
    .grid { display: grid; grid-template-columns: 1.1fr 0.9fr; gap: 14px; }
    @media (max-width: 920px) { .grid { grid-template-columns: 1fr; } }
    pre {
      margin: 0; white-space: pre-wrap; word-break: break-word; font-size: 12.5px;
      line-height: 1.55; max-height: 440px; overflow: auto;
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
          <h1>M Control Tower — Sade Denetim &amp; Kreatif Afiş Koçu</h1>
          <p class="sub">Buton &amp; oyun açılış kontrolü, sayı/versiyon uyuşmazlık dedektifi (ör. Gemini23 vs Gemini2), CSS vitrin tarama ve E-Tablolar çıktısı.</p>
        </div>
      </div>
      <div class="badges">
        <div class="badge" id="serperBadge">Dış Kontrol: Hazır</div>
        <div class="badge" id="diffBadge">Değişenler: İlk Tarama</div>
        <div class="badge" id="aiBadge">Özet Dili: Sade Türkçe</div>
      </div>
    </div>

    <div class="inputs">
      <input id="siteUrl" value="https://maltcasino1757.com/tr" placeholder="Site URL (örn: https://maltcasino1757.com/tr)">
      <input id="smsEndpoint" placeholder="SMS/OTP Ucu (opsiyonel; boşsa sayfa taranır)">
      <input id="gameLimit" type="number" min="1" max="15" value="6" placeholder="Oyun testi (6)">
    </div>

    <div class="actions">
      <button class="btn-gold" onclick="runAudit()">Denetimi Başlat</button>
      <button class="btn-ok" onclick="copyBox('tsvOut')">E-Tabloya (TSV) Kopyala</button>
      <button class="btn-ghost" onclick="copyManagerNote()">Yönetici Mesajı Kopyala</button>
    </div>

    <div class="status" id="status"></div>
    <div class="headline" id="headlineBox">Denetim başlatıldığında ilk cümlede sitenin genel sağlık durumunu ve değişenleri göreceksin.</div>

    <div class="cards">
      <div class="card"><div class="k">Genel Puan</div><div class="v v-ok" id="cScore">-</div></div>
      <div class="card"><div class="k">Çalışmayan Link/Buton</div><div class="v v-bad" id="cBroken">-</div></div>
      <div class="card"><div class="k">JS Menü (Normal)</div><div class="v v-warn" id="cSpa">-</div></div>
      <div class="card"><div class="k">Ad/Görsel Uyumsuz</div><div class="v v-warn" id="cMismatch">-</div></div>
      <div class="card"><div class="k">Açılmayan Oyun</div><div class="v v-bad" id="cGameErr">-</div></div>
      <div class="card"><div class="k">Afiş Revizesi</div><div class="v v-warn" id="cAds">-</div></div>
    </div>

    <div class="box">
      <div class="box-h">Herkesin Anlayacağı Özet, Değişenler &amp; Öncelikli Adımlar</div>
      <div class="finding-list" id="findingsList"><div style="color:var(--muted);font-size:13px">Henüz tarama yapılmadı.</div></div>
    </div>

    <div class="box">
      <div class="box-h">Görsel &amp; Başlık Kıyas Kartları (SS / Önizleme)</div>
      <div class="ss-grid" id="ssGrid"><span style="color:var(--muted);font-size:13px">İnceleme gerektiren görsel çıkmadı.</span></div>
    </div>

    <div class="box">
      <div class="box-h">Reklam Afiş Koçu — Segmentli Revize Fikirleri &amp; Örnek Varyantlar</div>
      <div class="ad-grid" id="adGrid"><span style="color:var(--muted);font-size:13px">Tarama sonrası reklam/kampanya afişleri için alternatif yönlendirmeler burada listelenir.</span></div>
    </div>

    <div class="grid">
      <div class="box">
        <div class="box-h">Kısa Yönetici Notu (Paylaşıma Hazır)</div>
        <pre id="managerNoteOut"></pre>
      </div>
      <div class="box">
        <div class="box-h">E-Tablolar (TSV) — A1 Hücresine Yapıştır</div>
        <pre id="tsvOut"></pre>
      </div>
    </div>
  </div>

  <script>
    let lastManagerNote = "";

    async function runAudit() {
      const url = document.getElementById("siteUrl").value.trim();
      const sms_endpoint = document.getElementById("smsEndpoint").value.trim();
      const game_limit = parseInt(document.getElementById("gameLimit").value || "6", 10);
      const status = document.getElementById("status");
      if (!url) { status.textContent = "Lütfen önce bir site adresi gir."; return; }
      status.textContent = "Butonlar, oyun açılışları, ad-görsel uyuşmazlıkları ve afişler inceleniyor...";
      try {
        const res = await fetch("/api/inspect", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ url, sms_endpoint, game_limit })
        });
        const raw = await res.text();
        let d;
        try { d = JSON.parse(raw); } catch (_) {
          status.textContent = `Sunucu beklenmeyen yanıt verdi (HTTP ${res.status}).`;
          return;
        }
        if (!res.ok) { status.textContent = "Hata: " + (d.error || "Tarama yapılamadı."); return; }

        document.getElementById("serperBadge").textContent = "Dış Kontrol: " + d.serper_status;
        document.getElementById("diffBadge").textContent = "Değişenler: " + (d.diff_summary || "İlk Tarama");
        document.getElementById("aiBadge").textContent = "Özet: " + d.ai_mode;
        document.getElementById("headlineBox").textContent = d.headline;
        document.getElementById("cScore").textContent = d.score + "/100";
        document.getElementById("cBroken").textContent = d.counts.real_broken_links;
        document.getElementById("cSpa").textContent = d.counts.spa_buttons;
        document.getElementById("cMismatch").textContent = d.counts.mismatched_games;
        document.getElementById("cGameErr").textContent = d.counts.broken_games;
        document.getElementById("cAds").textContent = (d.creative_ideas || []).length;

        const findings = d.findings || [];
        document.getElementById("findingsList").innerHTML = findings.map(f => `
          <div class="finding ${f.level}">
            <div class="finding-top"><span>${escapeHtml(f.title)}</span><span>${escapeHtml(f.tag)}</span></div>
            <div class="finding-desc">${escapeHtml(f.detail)}</div>
            <div class="finding-act">Yapılacak: ${escapeHtml(f.action)}</div>
          </div>
        `).join("");

        const shots = d.screenshots || [];
        document.getElementById("ssGrid").innerHTML = shots.length
          ? shots.map(s => `
              <div class="ss-card">
                <img src="${escapeHtml(s.image_url)}" alt="${escapeHtml(s.title)}" onerror="this.style.opacity=0.2">
                <div class="ss-tag">${escapeHtml(s.kind)}</div>
                <div style="font-weight:700;font-size:13.5px;margin-top:6px;color:#f5f2e8">${escapeHtml(s.title)}</div>
                <div style="font-size:12px;color:#a4a9b3;margin-top:4px;line-height:1.45">${escapeHtml(s.reason)}</div>
              </div>
            `).join("")
          : "<span style='color:var(--muted);font-size:13px'>İnceleme gerektiren görsel çıkmadı.</span>";

        const ads = d.creative_ideas || [];
        document.getElementById("adGrid").innerHTML = ads.length
          ? ads.map((ad, idx) => `
              <div class="ad-card">
                <div class="ad-meta">
                  <span class="pill">${escapeHtml(ad.segment || "Kampanya")}</span>
                  ${ad.issue_flag ? `<span class="pill pill-bad">${escapeHtml(ad.issue_flag)}</span>` : ""}
                </div>
                <div class="ad-imgs">
                  <img src="${escapeHtml(ad.image_url)}" alt="${escapeHtml(ad.title)}" onerror="this.style.opacity=0.2">
                  <div class="ad-placeholder" id="genBox_${idx}">Örnek görsel için aşağıdaki butona bas</div>
                </div>
                <div class="ad-src" id="genSrc_${idx}"></div>
                <div style="font-weight:700;font-size:13.5px;color:#f3d678">${escapeHtml(ad.title)}</div>
                <div style="font-size:12px;color:#a4a9b3">${escapeHtml(ad.critique)}</div>
                <ul class="ad-ideas">
                  ${(ad.concepts || []).map(c => `<li>${escapeHtml(c)}</li>`).join("")}
                </ul>
                <div class="ad-prompt">${escapeHtml(ad.prompt)}</div>
                <div style="display:flex;gap:8px;flex-wrap:wrap">
                  <button class="btn-ghost btn-mini" onclick="copyText(${idx})">Promptu Kopyala</button>
                  <button class="btn-gold btn-mini" onclick="generateVariant(${idx})">Örnek Görsel Üret</button>
                </div>
              </div>
            `).join("")
          : "<span style='color:var(--muted);font-size:13px'>Afiş/kampanya görseli bulunamadı.</span>";

        window.__lastAds = ads;
        lastManagerNote = d.manager_note || "";
        document.getElementById("managerNoteOut").textContent = lastManagerNote;
        document.getElementById("tsvOut").textContent = d.tsv;
        status.textContent = `Tamamlandı (${d.elapsed_sec} sn) — ${d.diff_summary || "İlk tarama"} — SMS: ${d.sms_short}.`;
      } catch (e) {
        status.textContent = "Bağlantı sorunu: " + e;
      }
    }

    function escapeHtml(str) {
      return String(str || "").replace(/[&<>"']/g, m => ({ "&":"&amp;","<":"&lt;",">":"&gt;","\\"":"&quot;","'":"&#39;" }[m]));
    }

    function copyText(idx) {
      const ad = (window.__lastAds || [])[idx];
      if (!ad) return;
      navigator.clipboard.writeText(ad.prompt);
      document.getElementById("status").textContent = "Afiş promptu panoya kopyalandı.";
    }

    async function generateVariant(idx) {
      const ad = (window.__lastAds || [])[idx];
      const box = document.getElementById("genBox_" + idx);
      const srcEl = document.getElementById("genSrc_" + idx);
      if (!ad || !box) return;
      box.textContent = "Örnek varyant hazırlanıyor...";
      if (srcEl) srcEl.textContent = "";
      try {
        const res = await fetch("/api/creative-variant", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ title: ad.title, image_url: ad.image_url, prompt: ad.prompt })
        });
        const d = await res.json();
        if (!res.ok) { box.textContent = d.error || "Üretilemedi."; return; }
        if (d.image_data_or_url) {
          box.outerHTML = `<img id="genBox_${idx}" src="${escapeHtml(d.image_data_or_url)}" alt="Örnek varyant" style="width:100%;height:120px;object-fit:cover;border-radius:8px;border:1px solid rgba(212,175,55,0.45)">`;
          if (srcEl && d.source) srcEl.textContent = "Kaynak: " + d.source;
        } else {
          box.textContent = d.note || "Görsel üretilemedi; prompt hazır.";
        }
      } catch (_) {
        box.textContent = "Varyant isteği başarısız.";
      }
    }

    function copyBox(id) {
      const txt = document.getElementById(id).textContent.trim();
      if (!txt) return;
      navigator.clipboard.writeText(txt);
      document.getElementById("status").textContent = "Tablo kopyalandı. E-Tablolar'da A1 hücresine Ctrl+V yap.";
    }

    function copyManagerNote() {
      if (!lastManagerNote) return;
      navigator.clipboard.writeText(lastManagerNote);
      document.getElementById("status").textContent = "Yönetici notu kopyalandı.";
    }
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


def tokens(text):
    words = re.findall(r"[a-z0-9çğıöşü]+", normalize_stem(text))
    return {w for w in words if len(w) > 2 and w not in GENERIC_ICON_WORDS}


def is_suspicious_title(title):
    t = (title or "").strip()
    if not t or len(t) < 2:
        return True
    if re.fullmatch(r"[\d\W_]+", t):
        return True
    if any(k in t.lower() for k in ("undefined", "null", "nan", "lorem", "test title")):
        return True
    return False


def check_title_image_mismatch(title, img_url, img_alt=""):
    file_name = os.path.basename(urlparse(img_url or "").path)
    file_toks = tokens(file_name)
    title_toks = tokens(title)

    # 1. Sayı / versiyon / seri uyuşmazlığı (örn: Gemini23 vs Gemini2)
    title_nums = extract_numbers(title)
    img_nums = extract_numbers(f"{file_name} {img_alt}")
    if title_nums and img_nums and title_nums != img_nums:
        return True, "Versiyon / Sayı Uyuşmazlığı", (
            f"Başlıkta '{title}' ({', '.join(title_nums)}) var, görselde/dosyada '{file_name}' "
            f"({', '.join(img_nums)}) görünüyor."
        )

    # 2. Kısa/kompakt isimlerde harf-rakam eksikliği (örn: gemini23 vs gemini2)
    t_comp = compact_alnum(title)
    f_comp = compact_alnum(file_name)
    if len(t_comp) >= 4 and len(f_comp) >= 3:
        ratio = difflib.SequenceMatcher(None, t_comp, f_comp).ratio()
        if (t_comp in f_comp or f_comp in t_comp) and t_comp != f_comp and ratio < 0.96:
            return True, "Ad-Görsel Eksik/Fazla Karakter", (
                f"Başlık '{title}' ile görsel dosyası '{file_name}' birebir aynı değil."
            )

    # 3. Kelime kesişimi kontrolü
    if (
        file_toks
        and not file_toks.issubset(GENERIC_ICON_WORDS)
        and title_toks
        and not (title_toks & file_toks)
    ):
        return True, "Ad-Görsel Uyuşmazlığı", (
            f"Kartta '{title}' yazıyor, görsel dosyası '{file_name}' görünüyor."
        )

    return False, "", ""


def classify_card_kind(title, img_url):
    low = (title or "").lower()
    file_low = os.path.basename(urlparse(img_url or "").path).lower()
    if low in NAV_WORDS or any(w in low for w in BANNER_WORDS) or any(
        k in file_low for k in ("banner", "promo", "cekilis", "yilbasi", "products-", "slider")
    ):
        return "banner"
    return "game"


def detect_segment(title, kind):
    low = (title or "").lower()
    if any(w in low for w in ("sms", "güvenli", "guvenli", "giriş", "giris", "vip")):
        return "Güven & Giriş"
    if any(w in low for w in ("turnuva", "çekiliş", "cekilis", "yarışma", "yarisma", "bilet", "ödül", "odul")):
        return "Turnuva / Bilet"
    if any(w in low for w in ("bonus", "discount", "kripto", "qr", "yatırım", "yatirim", "hoş geldin", "rakeback")):
        return "Yatırım / Bonus"
    if kind == "banner":
        return "Kampanya Vitrin"
    return "Oyun Kartı"


def build_creative_ideas(title, img_url, issue_flag="", width_hint=""):
    clean_title = (title or "Kampanya Afişi").strip()
    file_name = os.path.basename(urlparse(img_url or "").path) or "afis"
    segment = detect_segment(clean_title, classify_card_kind(clean_title, img_url))

    if issue_flag:
        critique = (
            f"'{clean_title}' kartında '{issue_flag}' tespit edildi ({file_name}). "
            "Doğru oyun/seri adı ve görsel eşleşmesi sağlandıktan sonra koyu-altın odakla yeniden üretilmeli."
        )
    else:
        critique = (
            f"'{clean_title}' ({segment}) görseli ({file_name}) vitrinde yer alıyor; "
            "ikincil rozetleri azaltıp tek odak noktası ve mobil okunabilirlik güçlendirilebilir."
        )

    concepts = [
        "Koyu Altın Odak: Arka planı yumuşatıp ana başlığı altın çerçevede tek satıra topla; alt rozetleri kaldır.",
        "Niş Farklılaştırma: Sol/sağ dengeyle görsel özneyi ayır, tek yüksek kontrastlı CTA alanı bırak.",
        "Mobil Dikey Varyant: Kenarlardaki küçük şart metinlerini kırpıp dikey kartlarda başlığı büyüt.",
    ]
    prompt = (
        f"Premium dark-gold {segment.lower()} promotional banner inspired by '{clean_title}' ({width_hint or 'wide ad'}), "
        "single headline zone, no secondary badges, no clutter, sharp typography, high contrast gold CTA, "
        "studio lighting, avoid exact copy."
    )
    return segment, critique, concepts, prompt


def extract_css_bg_urls(soup, base_url):
    found = []
    seen = set()
    for el in soup.select("[style*='background']")[:80]:
        style = el.get("style") or ""
        m = re.search(r"""url\(\s*['"]?([^'")]+)['"]?\s*\)""", style, re.I)
        if not m:
            continue
        raw = m.group(1).strip()
        if raw.startswith("data:image/gif") or not raw:
            continue
        full = urljoin(base_url, raw)
        if full.startswith(("http://", "https://")) and full not in seen:
            seen.add(full)
            title = re.sub(r"\s+", " ", el.get_text(" ", strip=True))[:55] or "CSS Vitrin Afişi"
            found.append((title, full))
    return found[:12]


def probe_url(u, timeout=3.5):
    try:
        r = requests.head(u, timeout=timeout, allow_redirects=True, headers=HEADERS)
        if r.status_code in (403, 405) or r.status_code >= 400:
            r = requests.get(u, timeout=timeout + 1, allow_redirects=True, stream=True, headers=HEADERS)
        return r.status_code, r.url, ""
    except Exception as e:
        return 0, u, str(e)[:60]


def probe_game_launch(game_url, timeout=4.5):
    try:
        r = requests.get(game_url, timeout=timeout, allow_redirects=True, headers=HEADERS)
        if r.status_code >= 400:
            return False, f"sayfa açılmadı (yanıt kodu {r.status_code})"
        body = (r.text or "")[:10000].lower()
        for kw in ERROR_KEYWORDS:
            if kw in body:
                return False, f"açılış ekranında '{kw}' uyarısı görünüyor"
        soup = BeautifulSoup(r.text or "", "html.parser")
        iframe = soup.find("iframe", src=True)
        if iframe:
            isrc = urljoin(r.url, iframe["src"].strip())
            icode, _, _ = probe_url(isrc, timeout=3.5)
            if icode == 0 or icode >= 400:
                return False, "oyun penceresi (iframe) yüklenemedi"
        return True, "açılıyor"
    except Exception:
        return False, "bağlantı zaman aşımına uğradı"


def classify_link(el, base_url):
    label = re.sub(r"\s+", " ", el.get_text(" ", strip=True))[:45] or (el.get("aria-label") or "").strip() or "İsimsiz buton"
    href = (el.get("href") or "").strip()
    if el.name == "button":
        if el.has_attr("disabled") or el.get("aria-disabled") == "true":
            return "broken", label, "buton pasif görünüyor", None
        return "ok", label, "aktif", None
    if not href or href in ("#", "javascript:void(0)", "javascript:;"):
        return "spa", label, "sayfa içi JavaScript menüsü", None
    if href.startswith(("mailto:", "tel:")):
        return "ok", label, href, None
    return "probe", label, urljoin(base_url, href), urljoin(base_url, href)


def check_sms(soup, html_text, base_url, custom_endpoint):
    target = (custom_endpoint or "").strip()
    source = "manuel adres"
    if target and urlparse(target).path in ("", "/") and urlparse(target).netloc == urlparse(base_url).netloc:
        target = ""
    if not target:
        for f in soup.find_all("form"):
            act = (f.get("action") or "").strip()
            blob = (act + " " + f.get_text(" ", strip=True)).lower()
            if any(k in blob for k in ("sms", "otp", "phone", "telefon", "dogrula", "verify")):
                target = urljoin(base_url, act) if act else ""
                source = "sayfa formu"
                break
    if not target:
        m = re.search(r"""["'](/[^"']*(?:sms|otp|verify-phone|send-code|validatesmscode)[^"']*)["']""", html_text, re.I)
        if m:
            target = urljoin(base_url, m.group(1))
            source = "doğrulama ucu"
    if not target:
        return "KONTROL EDİLEMEDİ", "SMS doğrulama adresi bulunamadı; istersen elle girebilirsin."
    try:
        r = requests.options(target, timeout=3.5, headers=HEADERS)
        code = r.status_code
        if code >= 400:
            code = requests.get(target, timeout=3.5, headers=HEADERS).status_code
        if code in (200, 204, 400, 401, 403, 405, 422):
            return "UÇ AÇIK (DOĞRULAMA GEREKİR)", f"{source} yanıt veriyor; gerçek SMS iletimi ayrıca test edilmeli."
        return "DİKKAT", f"{source} beklenmeyen yanıt verdi (kod {code})."
    except Exception:
        return "ERİŞİM SORUNU", f"{source} adresine ulaşılamadı."


def run_serper(domain, failing_providers):
    api_key = os.environ.get("SERPER_API_KEY", "").strip()
    if not api_key:
        return "Anahtar Yok", []
    queries = [f"{domain} outage OR maintenance OR status"]
    for prov, *_ in failing_providers[:1]:
        queries.append(f"{prov} server error OR outage")
    notes, ok_count = [], 0
    for q in queries:
        try:
            r = requests.post(
                "https://google.serper.dev/search",
                headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
                json={"q": q, "num": 2},
                timeout=6,
            )
            r.raise_for_status()
            ok_count += 1
            for item in (r.json().get("organic") or [])[:2]:
                host = urlparse(item.get("link", "")).netloc
                title = (item.get("title") or "").strip()
                if "downdetector" in host or "statusgator" in host:
                    notes.append(f"Resmi kesinti kaydı yok; üçüncü parti takip sayfası listelendi ({host}).")
                else:
                    notes.append(f"{title} ({host})")
        except Exception:
            notes.append("Dış durum araması zaman aşımına uğradı.")
    return (f"Aktif ({ok_count}/{len(queries)})" if ok_count else "Hata"), notes


def build_human_summary(payload, findings, serper_notes):
    base_lines = [
        f"• Site: {payload['url']} — Genel puan: {payload['score']}/100",
        f"• Çalışmayan link/buton: {payload['counts']['real_broken_links']} | JS menü (normal): {payload['counts']['spa_buttons']}",
        f"• Açılmayan oyun: {payload['counts']['broken_games']} | Ad/görsel uyumsuz: {payload['counts']['mismatched_games']}",
        f"• SMS: {payload['sms_short']} ({payload['sms_detail']})",
    ]
    if serper_notes:
        base_lines.append("• Dış not: " + serper_notes[0])

    prompt_txt = "\n".join(f"- {f['title']}: {f['detail']}" for f in findings[:8])
    sys_msg = "Teknik terim kullanmadan, Türkçe 3 kısa maddeyle site durumunu ve yapılacakları özetle:\n" + prompt_txt

    # 1. Gemini API (varsa)
    gem_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if gem_key:
        gem_model = (os.environ.get("GEMINI_MODEL") or "gemini-2.5-flash").strip()
        try:
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{quote(gem_model, safe='')}:generateContent",
                headers={"x-goog-api-key": gem_key, "Content-Type": "application/json"},
                json={"contents": [{"parts": [{"text": sys_msg}]}]},
                timeout=12,
            )
            r.raise_for_status()
            parts = (((r.json().get("candidates") or [{}])[0].get("content") or {}).get("parts") or [])
            txt = " ".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
            if txt:
                return f"Gemini ({gem_model})", txt
        except Exception:
            pass

    # 2. OpenRouter (varsa)
    or_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if or_key:
        model = os.environ.get("OPENROUTER_MODEL", "openai/gpt-4o").strip()
        try:
            r = requests.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={"Authorization": f"Bearer {or_key}", "Content-Type": "application/json"},
                json={"model": model, "messages": [{"role": "user", "content": sys_msg}], "temperature": 0.2},
                timeout=10,
            )
            r.raise_for_status()
            return f"AI ({model})", r.json()["choices"][0]["message"]["content"].strip()
        except Exception:
            pass

    # 3. Pollinations Text (varsa)
    poll_key = (os.environ.get("POLLINATIONS_API_KEY") or os.environ.get("POLLINATIONS_KEY") or "").strip()
    poll_text_model = (os.environ.get("POLLINATIONS_TEXT_MODEL") or "openai/gpt-5.4-nano").strip()
    if poll_key:
        try:
            r = requests.post(
                "https://gen.pollinations.ai/v1/chat/completions",
                headers={"Authorization": f"Bearer {poll_key}", "Content-Type": "application/json"},
                json={"model": poll_text_model, "messages": [{"role": "user", "content": sys_msg}], "temperature": 0.2},
                timeout=12,
            )
            r.raise_for_status()
            return f"Pollinations ({poll_text_model})", r.json()["choices"][0]["message"]["content"].strip()
        except Exception:
            pass

    return "Sade Türkçe", "\n".join(base_lines)


def _generate_with_magic_hour_sdk(title, prompt):
    mh_token = os.getenv("MAGIC_HOUR_API_KEY", "").strip()
    if not mh_token or MagicHourClient is None:
        return ""
    model = (os.getenv("MAGICHOUR_IMAGE_MODEL") or "z-image-turbo").strip()
    resolution = (os.getenv("MAGICHOUR_RESOLUTION") or "640px").strip()
    with tempfile.TemporaryDirectory() as tmpdir:
        client = MagicHourClient(token=mh_token)
        res = client.v1.ai_image_generator.generate(
            image_count=1,
            style={"prompt": prompt, "tool": "general"},
            aspect_ratio="16:9",
            model=model,
            name=(title or "M Control Tower Banner")[:80],
            resolution=resolution,
            wait_for_completion=True,
            download_outputs=True,
            download_directory=tmpdir,
        )
        files = []
        for ext in ("*.png", "*.jpg", "*.jpeg", "*.webp"):
            files.extend(glob.glob(os.path.join(tmpdir, ext)))
        if files:
            chosen = files[0]
            ext = os.path.splitext(chosen)[1].lower().lstrip(".") or "png"
            mime = "image/jpeg" if ext == "jpg" else f"image/{ext}"
            with open(chosen, "rb") as fh:
                b64 = base64.b64encode(fh.read()).decode("ascii")
            return f"data:{mime};base64,{b64}"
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
            r = requests.get(
                f"https://gen.pollinations.ai/image/{encoded}",
                params={"model": poll_model, "width": 1024, "height": 576, "nologo": "true"},
                headers={"Authorization": f"Bearer {poll_key}", **HEADERS},
                timeout=35,
            )
            if r.ok:
                ctype = (r.headers.get("Content-Type") or "").lower()
                if "image/" in ctype and len(r.content) > 512:
                    b64 = base64.b64encode(r.content).decode("ascii")
                    return f"data:{ctype};base64,{b64}", f"Pollinations gen ({poll_model})"
        except Exception:
            pass
    try:
        r = requests.get(
            f"https://image.pollinations.ai/prompt/{encoded}",
            params={"width": 768, "height": 768, "nologo": "true"},
            headers=HEADERS,
            timeout=35,
        )
        if r.ok:
            ctype = (r.headers.get("Content-Type") or "").lower()
            if "image/" in ctype and len(r.content) > 512:
                b64 = base64.b64encode(r.content).decode("ascii")
                return f"data:{ctype};base64,{b64}", "Pollinations Classic"
    except Exception:
        pass
    return "", ""


def compute_diff(host, current_cards, current_broken_games, current_creative_titles):
    prev = LAST_AUDIT_SNAPSHOT.get(host)
    curr_sig = {
        "cards": {hashlib.sha1(f"{t}|{img}".encode("utf-8")).hexdigest() for t, img in current_cards},
        "broken_games": set(current_broken_games),
        "creative": set(current_creative_titles),
    }
    LAST_AUDIT_SNAPSHOT[host] = curr_sig
    if not prev:
        return "İlk Tarama", []
    new_cards = len(curr_sig["cards"] - prev["cards"])
    new_broken = sorted(curr_sig["broken_games"] - prev["broken_games"])
    new_ads = sorted(curr_sig["creative"] - prev["creative"])
    notes = []
    if new_cards:
        notes.append(f"{new_cards} yeni/değişen kart görseli")
    if new_broken:
        notes.append(f"yeni açılmayan oyun: {', '.join(new_broken[:3])}")
    if new_ads:
        notes.append(f"yeni afiş revizesi: {', '.join(new_ads[:3])}")
    if not notes:
        return "Değişiklik Yok", []
    return " | ".join(notes), notes


@app.route("/")
def home():
    return render_template_string(HTML_PAGE)


@app.route("/api/creative-variant", methods=["POST"])
def api_creative_variant():
    body = request.get_json(silent=True) or {}
    title = (body.get("title") or "Kampanya Afişi").strip()
    prompt = (body.get("prompt") or "").strip()
    image_url = (body.get("image_url") or "").strip()
    if not prompt:
        return jsonify({"error": "Prompt eksik."}), 400

    # 1. Magic Hour Resmi SDK (varsa)
    try:
        mh_img = _generate_with_magic_hour_sdk(title, prompt)
        if mh_img:
            mh_model = (os.getenv("MAGICHOUR_IMAGE_MODEL") or "z-image-turbo").strip()
            return jsonify({"image_data_or_url": mh_img, "source": f"Magic Hour SDK ({mh_model})"})
    except Exception:
        pass

    # 2. Pollinations gen.pollinations.ai + Classic fallback
    poll_img, poll_src = _generate_with_pollinations(prompt)
    if poll_img:
        return jsonify({"image_data_or_url": poll_img, "source": poll_src})

    # 3. OpenRouter (varsa)
    or_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    img_model = os.environ.get("OPENROUTER_IMAGE_MODEL", "").strip()
    if or_key and img_model:
        try:
            content = [{"type": "text", "text": prompt}]
            if image_url:
                content.append({"type": "image_url", "image_url": {"url": image_url}})
            r = requests.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={"Authorization": f"Bearer {or_key}", "Content-Type": "application/json"},
                json={"model": img_model, "messages": [{"role": "user", "content": content}]},
                timeout=25,
            )
            r.raise_for_status()
            msg = ((r.json().get("choices") or [{}])[0].get("message") or {})
            images = msg.get("images") or []
            if images and isinstance(images[0], dict):
                url_out = (images[0].get("image_url") or {}).get("url") or images[0].get("url")
                if url_out:
                    return jsonify({"image_data_or_url": url_out, "source": "OpenRouter"})
        except Exception:
            pass

    # 4. Cloudflare Workers AI (varsa)
    cf_token = (os.environ.get("CF_API_KEY") or os.environ.get("CLOUDFLARE_API_TOKEN") or "").strip()
    cf_acc = os.environ.get("CF_ACCOUNT_ID", "").strip()
    cf_model = (os.environ.get("CF_IMAGE_MODEL") or "@cf/black-forest-labs/flux-1-schnell").strip()
    if cf_token and cf_acc:
        try:
            cf_url = f"https://api.cloudflare.com/client/v4/accounts/{cf_acc}/ai/run/{cf_model}"
            r = requests.post(
                cf_url,
                headers={"Authorization": f"Bearer {cf_token}", "Content-Type": "application/json"},
                json={"prompt": prompt},
                timeout=30,
            )
            if r.ok:
                ctype = (r.headers.get("Content-Type") or "").lower()
                if "image/" in ctype:
                    b64 = base64.b64encode(r.content).decode("ascii")
                    return jsonify({"image_data_or_url": f"data:{ctype};base64,{b64}", "source": "Cloudflare Workers AI"})
                data = r.json()
                res_obj = data.get("result") or {}
                if isinstance(res_obj, dict) and res_obj.get("image"):
                    return jsonify({"image_data_or_url": f"data:image/png;base64,{res_obj['image']}", "source": "Cloudflare Workers AI"})
        except Exception:
            pass

    # 5. Harici snapshot ucu (varsa)
    shot_api = os.environ.get("SCREENSHOT_API_URL", "").strip()
    if shot_api and image_url:
        return jsonify({"image_data_or_url": shot_api.replace("{url}", quote(image_url, safe="")), "source": "Snapshot"})

    # 6. Serper Images fallback
    serper_key = os.environ.get("SERPER_API_KEY", "").strip()
    if serper_key:
        try:
            r = requests.post(
                "https://google.serper.dev/images",
                headers={"X-API-KEY": serper_key, "Content-Type": "application/json"},
                json={"q": f"{title} dark gold promotional banner design", "num": 3},
                timeout=10,
            )
            if r.ok:
                imgs = r.json().get("images") or []
                for item in imgs:
                    candidate = (item.get("imageUrl") or "").strip()
                    if candidate.startswith(("http://", "https://")):
                        return jsonify({"image_data_or_url": candidate, "source": "Serper İlham"})
        except Exception:
            pass

    return jsonify({"note": "Görsel üretilemedi; prompt panoya kopyalanıp hazır."})


@app.errorhandler(Exception)
def handle_any_error(err):
    return jsonify({"error": f"Beklenmeyen bir sorun oluştu: {str(err)[:160]}"}), 500


@app.route("/api/inspect", methods=["POST"])
def api_inspect():
    started = time.monotonic()
    max_seconds = 24.0

    body = request.get_json(silent=True) or {}
    raw_url = (body.get("url") or "").strip()
    sms_ep = (body.get("sms_endpoint") or "").strip()
    try:
        game_limit = max(1, min(15, int(body.get("game_limit") or 6)))
    except Exception:
        game_limit = 6

    if not raw_url:
        return jsonify({"error": "Lütfen bir site adresi gir."}), 400
    if not raw_url.startswith(("http://", "https://")):
        raw_url = "https://" + raw_url

    try:
        page = requests.get(raw_url, timeout=8, headers=HEADERS)
        page.raise_for_status()
    except Exception as e:
        return jsonify({"error": f"Siteye şu an ulaşılamıyor ({str(e)[:90]})."}), 400

    soup = BeautifulSoup(page.text, "html.parser")

    real_broken_links, spa_buttons = [], []
    link_targets, seen_links = [], set()
    for el in soup.find_all(["a", "button"])[:140]:
        kind, label, detail, full = classify_link(el, page.url)
        if kind == "broken":
            real_broken_links.append((label, detail))
        elif kind == "spa":
            spa_buttons.append((label, detail))
        elif kind == "probe" and full and full not in seen_links and len(link_targets) < 20:
            seen_links.add(full)
            link_targets.append((label, full))

    with ThreadPoolExecutor(max_workers=6) as ex:
        fut_map = {ex.submit(probe_url, u): (lbl, u) for lbl, u in link_targets}
        for fut in as_completed(fut_map, timeout=6):
            if time.monotonic() - started > max_seconds:
                break
            lbl, u = fut_map[fut]
            try:
                code, _, _ = fut.result(timeout=1)
                if code == 0 or code >= 400:
                    real_broken_links.append((lbl, f"sayfa yanıt vermiyor (kod {code})"))
            except Exception:
                pass

    missing_images, review_cards, broken_games, screenshots, creative_ideas = [], [], [], [], []
    provider_stats = defaultdict(lambda: {"total": 0, "failed": 0, "games": []})
    seen_games, card_records = set(), []

    cards = soup.select("[class*='game'], [class*='slot'], [data-game], [data-provider], article, .card")
    for card in cards[:120]:
        img = card.find("img")
        link = card.find("a", href=True)
        if not img and not link:
            continue
        img_alt = ((img.get("alt") or img.get("title") or "") if img else "").strip()
        title = (
            card.get("data-game-name") or card.get("data-title")
            or img_alt
            or re.sub(r"\s+", " ", card.get_text(" ", strip=True))[:55]
        ).strip()
        if not title or len(title) < 2 or title in seen_games:
            continue
        seen_games.add(title)
        provider = (card.get("data-provider") or card.get("data-vendor") or "Sağlayıcı belirtilmemiş").strip()
        provider_stats[provider]["total"] += 1

        src = (img.get("src") or img.get("data-src") or img.get("data-lazy-src") or "").strip() if img else ""
        full_img = urljoin(page.url, src) if (src and not src.startswith("data:image/gif")) else ""
        g_url = urljoin(page.url, link["href"].strip()) if link else ""
        if g_url.endswith("#") or not g_url.startswith(("http://", "https://")):
            g_url = ""
        card_records.append((title, img_alt, provider, bool(img), full_img, g_url))

    for css_title, css_img in extract_css_bg_urls(soup, page.url):
        if css_title not in seen_games:
            seen_games.add(css_title)
            card_records.append((css_title, "", "CSS Vitrin", True, css_img, ""))

    img_urls = sorted({r[4] for r in card_records if r[4]})[:35]
    img_status = {}
    if img_urls and (time.monotonic() - started) < max_seconds - 5:
        with ThreadPoolExecutor(max_workers=6) as ex:
            futs = {ex.submit(probe_url, u): u for u in img_urls}
            for fut in as_completed(futs, timeout=6):
                u = futs[fut]
                try:
                    code, _, _ = fut.result(timeout=1)
                    img_status[u] = code
                except Exception:
                    img_status[u] = 0

    game_targets = []
    seen_creative = set()
    for title, img_alt, provider, has_img, full_img, g_url in card_records:
        kind = classify_card_kind(title, full_img)
        issue_flag = ""
        mismatch = False

        if is_suspicious_title(title) and kind == "game":
            issue_flag = "Hatalı Oyun Adı"
            mismatch = True
            review_cards.append((title, provider, "Kart başlığı boş veya bozuk görünüyor."))

        if not has_img or not full_img:
            if kind == "game":
                missing_images.append((title, provider, "kart görseli eksik"))
                issue_flag = issue_flag or "Görsel Eksik"
        else:
            code = img_status.get(full_img, 200)
            if code == 0 or code >= 400:
                missing_images.append((title, provider, f"görsel yüklenemedi (kod {code})"))
                issue_flag = issue_flag or f"Görsel Hata ({code})"
            else:
                if kind == "game":
                    is_mis, mis_flag, mis_detail = check_title_image_mismatch(title, full_img, img_alt)
                    if is_mis:
                        mismatch = True
                        issue_flag = issue_flag or mis_flag
                        review_cards.append((title, provider, mis_detail))

                if (kind == "banner" or mismatch) and full_img not in seen_creative and len(creative_ideas) < 8:
                    seen_creative.add(full_img)
                    segment, critique, concepts, prompt = build_creative_ideas(title, full_img, issue_flag=issue_flag)
                    creative_ideas.append({
                        "title": title, "segment": segment, "issue_flag": issue_flag,
                        "image_url": full_img, "critique": critique,
                        "concepts": concepts, "prompt": prompt,
                    })
                    if len(screenshots) < 12:
                        file_name = os.path.basename(urlparse(full_img).path)
                        screenshots.append({
                            "kind": issue_flag or ("Kampanya / Afiş" if kind == "banner" else "Görsel-Ad Kontrolü"),
                            "title": title,
                            "image_url": full_img,
                            "reason": f"Kartta '{title}' görünüyor; dosya '{file_name}' ile görsel kontrolü önerilir.",
                        })
        if g_url and kind == "game" and len(game_targets) < game_limit:
            game_targets.append((title, provider, full_img, g_url, mismatch))

    if game_targets and (time.monotonic() - started) < max_seconds - 4:
        with ThreadPoolExecutor(max_workers=4) as ex:
            futs = {ex.submit(probe_game_launch, item[3]): item for item in game_targets}
            for fut in as_completed(futs, timeout=7):
                title, provider, full_img, g_url, mismatch = futs[fut]
                try:
                    ok, reason = fut.result(timeout=1)
                except Exception:
                    ok, reason = False, "açılışta zaman aşımı oldu"
                if not ok:
                    broken_games.append((title, provider, reason))
                    provider_stats[provider]["failed"] += 1
                    provider_stats[provider]["games"].append(title)
                    if full_img and len(screenshots) < 12:
                        screenshots.append({
                            "kind": "Açılış Sorunu",
                            "title": title,
                            "image_url": full_img,
                            "reason": f"Kartta '{title}' görünüyor; açılışta {reason}.",
                        })

    failing_providers = [
        (p, st["failed"], st["total"])
        for p, st in provider_stats.items() if st["failed"] > 0
    ]

    host = urlparse(page.url).netloc
    diff_summary, diff_notes = compute_diff(
        host,
        [(r[0], r[4]) for r in card_records],
        [g for g, _, _ in broken_games],
        [ad["title"] for ad in creative_ideas],
    )

    sms_short, sms_detail = check_sms(soup, page.text, page.url, sms_ep)
    serper_status, serper_notes = run_serper(host, failing_providers)

    penalty = min(
        80,
        len(real_broken_links) * 8 + len(missing_images) * 4 + len(review_cards) * 3
        + len(broken_games) * 7 + (10 if sms_short in ("ERİŞİM SORUNU", "DİKKAT") else 0),
    )
    score = max(0, 100 - penalty)

    findings = []
    if diff_notes:
        findings.append({
            "level": "info", "tag": "Değişenler", "title": "Önceki taramaya göre yenilenen alanlar",
            "detail": " • " + " | ".join(diff_notes),
            "action": "Yeni eklenen kart ve afiş varyantlarını onay kuyruğuna alın.",
        })
    if real_broken_links:
        findings.append({
            "level": "crit", "tag": "Kritik", "title": f"{len(real_broken_links)} bağlantı/buton açılmıyor",
            "detail": ", ".join(x[0] for x in real_broken_links[:5]) + " sayfalarına erişilemiyor.",
            "action": "Bu buton ve linklerin yönlendirme adreslerini yenileyin.",
        })
    if broken_games:
        findings.append({
            "level": "crit", "tag": "Oyun", "title": f"{len(broken_games)} oyunda giriş sorunu var",
            "detail": ", ".join(f"{g} ({r})" for g, _, r in broken_games[:4]),
            "action": "İlgili sağlayıcıyı kontrol edin ve yedek masaya yönlendirin.",
        })
    if review_cards:
        findings.append({
            "level": "", "tag": "Ad/Görsel", "title": f"{len(review_cards)} kartta ad veya görsel uyuşmazlığı var",
            "detail": ", ".join(f"{g}: {d}" for g, _, d in review_cards[:3]),
            "action": "Oyun başlığı ile görsel/versiyon numarasını (ör. Gemini23 vs Gemini2) eşitleyin.",
        })
    if creative_ideas:
        findings.append({
            "level": "", "tag": "Kreatif", "title": f"{len(creative_ideas)} kampanya/afiş için revize önerisi hazır",
            "detail": f"Örnek: '{creative_ideas[0]['title']}' ({creative_ideas[0]['segment']}) için koyu-altın odak ve mobil varyant üretildi.",
            "action": "Afiş Koçu kartlarından tek tıkla örnek varyant oluşturun.",
        })
    findings.append({
        "level": "info" if "AÇIK" in sms_short else "", "tag": "SMS",
        "title": f"SMS doğrulama durumu: {sms_short}",
        "detail": sms_detail,
        "action": "Canlı kampanya öncesi tek bir test numarasıyla kodun ulaştığını doğrulayın.",
    })
    findings.append({
        "level": "info", "tag": "Menü",
        "title": f"{len(spa_buttons)} menü/buton JavaScript ile çalışıyor (hata değil)",
        "detail": "Bu butonlar sayfa yenilemeden pencere veya sekme açtığı için kırık listesine alınmadı.",
        "action": "Ekstra işlem gerekmiyor; yalnızca mobilde dokunma tepkisini kontrol edin.",
    })

    headline = (
        f"Genel görünüm iyi ({score}/100): {len(screenshots)} önizleme, {len(creative_ideas)} afiş revizesi; değişenler: {diff_summary}."
        if not real_broken_links and not broken_games
        else f"Dikkat ({score}/100): {len(real_broken_links)} kırık link/buton, {len(broken_games)} açılmayan oyun; değişenler: {diff_summary}."
    )

    manager_note = "\n".join([
        f"Durum Raporu — {host}",
        headline,
        f"SMS Ucu: {sms_short}",
        f"Dış Durum Kontrolü: {serper_status}",
        f"Önizleme Kartı: {len(screenshots)} | Afiş Revizesi: {len(creative_ideas)}",
    ])

    tsv_rows = ["Önem\tAlan\tBaşlık\tKısa Açıklama\tÖnerilen Adım"]
    tsv_rows.append(f"Orta\tSMS\tSMS Doğrulama\t{sms_short} - {sms_detail}\tTest numarasıyla iletimi doğrula")
    for lbl, det in real_broken_links[:25]:
        tsv_rows.append(f"Yüksek\tBağlantı\t{lbl}\t{det}\tYönlendirmeyi düzelt")
    for g, p, det in missing_images[:25]:
        tsv_rows.append(f"Orta\tGörsel\t{g}\t{det} ({p})\tYeni görsel yükle")
    for g, p, det in review_cards[:25]:
        tsv_rows.append(f"Düşük\tVitrin\t{g}\t{det}\tGörseli ve oyun adını kontrol et")
    for g, p, det in broken_games[:25]:
        tsv_rows.append(f"Yüksek\tOyun\t{g}\t{det} ({p})\tSağlayıcıyı kontrol et")
    for ad in creative_ideas:
        tsv_rows.append(f"Fikir\t{ad['segment']}\t{ad['title']}\t{ad['issue_flag'] or ad['concepts'][0]}\t{ad['prompt']}")

    counts = {
        "real_broken_links": len(real_broken_links),
        "spa_buttons": len(spa_buttons),
        "missing_images": len(missing_images),
        "mismatched_games": len(review_cards),
        "broken_games": len(broken_games),
    }

    payload = {
        "url": page.url, "score": score, "counts": counts,
        "sms_short": sms_short, "sms_detail": sms_detail,
        "serper_status": serper_status, "diff_summary": diff_summary,
        "headline": headline, "findings": findings, "screenshots": screenshots,
        "creative_ideas": creative_ideas,
        "manager_note": manager_note, "tsv": "\n".join(tsv_rows),
        "elapsed_sec": round(time.monotonic() - started, 2),
    }
    ai_mode, ai_summary = build_human_summary(payload, findings, serper_notes)
    payload["ai_mode"] = ai_mode
    payload["ai_summary"] = ai_summary
    return jsonify(payload)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
