import os
import re
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from flask import Flask, jsonify, render_template_string, request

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
}

GENERIC_ICON_WORDS = {
    "products", "product", "fire", "dealer", "jackpot", "playing",
    "cards", "heart", "scroll", "down", "slot", "machine", "new",
    "icon", "logo", "banner", "thumb", "menu", "nav",
}

HTML_PAGE = """<!doctype html>
<html lang="tr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>M Control Tower — Vitrin, Oyun & SMS Denetleyici</title>
  <style>
    :root {
      --bg: #07090d; --panel: #10141c; --panel-2: #0b0e14; --border: #2a2416;
      --gold: #d4af37; --gold-soft: #f3d678; --text: #f5f2e8; --muted: #9fa3ad;
      --ok: #22c55e; --warn: #f59e0b; --bad: #ef4444;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0; padding: 24px; font-family: Inter, Arial, sans-serif;
      background: radial-gradient(circle at top, #171207 0%, var(--bg) 55%); color: var(--text);
    }
    .wrap {
      max-width: 1240px; margin: 0 auto; background: var(--panel);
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
    .status { font-size: 13px; color: var(--gold-soft); min-height: 20px; margin-bottom: 14px; }
    .cards { display: grid; grid-template-columns: repeat(6, 1fr); gap: 10px; margin-bottom: 18px; }
    @media (max-width: 1050px) { .cards { grid-template-columns: repeat(2, 1fr); } }
    .card { background: var(--panel-2); border: 1px solid var(--border); border-radius: 12px; padding: 12px; }
    .card .k { font-size: 11.5px; color: var(--muted); }
    .card .v { font-size: 22px; font-weight: 800; margin-top: 4px; }
    .v-ok { color: var(--ok); } .v-warn { color: var(--gold-soft); } .v-bad { color: var(--bad); }
    .box {
      background: var(--panel-2); border: 1px solid rgba(212, 175, 55, 0.25);
      border-radius: 12px; padding: 15px; margin-bottom: 16px;
    }
    .box-h { font-weight: 700; color: var(--gold-soft); margin-bottom: 8px; font-size: 14px; }
    .ss-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); gap: 12px; margin-bottom: 16px; }
    .ss-card { background: var(--panel-2); border: 1px solid rgba(239, 68, 68, 0.45); border-radius: 12px; padding: 10px; }
    .ss-card img { width: 100%; height: 130px; object-fit: cover; border-radius: 8px; background: #06070a; }
    .grid { display: grid; grid-template-columns: 1.1fr 0.9fr; gap: 14px; }
    @media (max-width: 920px) { .grid { grid-template-columns: 1fr; } }
    pre {
      margin: 0; white-space: pre-wrap; word-break: break-word; font-size: 12.5px;
      line-height: 1.55; max-height: 460px; overflow: auto;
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
          <h1>M Control Tower — Canlı Denetim</h1>
          <p class="sub">Gerçek kırık linkler, oyun giriş testi, görsel-ad uyuşmazlığı, SMS kontrolü ve Serper bağlamı.</p>
        </div>
      </div>
      <div class="badges">
        <div class="badge" id="serperBadge">Serper: Kontrol Edilmedi</div>
        <div class="badge" id="aiBadge">Özet: Hazır</div>
      </div>
    </div>

    <div class="inputs">
      <input id="siteUrl" placeholder="Site URL (örn: https://ornek-site.com)">
      <input id="smsEndpoint" placeholder="SMS/OTP Endpoint (opsiyonel; boşsa form aranır)">
      <input id="gameLimit" type="number" min="1" max="15" value="6" placeholder="Oyun testi (6)">
    </div>

    <div class="actions">
      <button class="btn-gold" onclick="runAudit()">Denetimi Başlat</button>
      <button class="btn-ok" onclick="copyBox('tsvOut')">E-Tabloya (TSV) Kopyala</button>
      <button class="btn-ghost" onclick="copyBox('reportOut')">Raporu Kopyala</button>
    </div>

    <div class="status" id="status"></div>

    <div class="cards">
      <div class="card"><div class="k">Sağlık Skoru</div><div class="v v-ok" id="cScore">-</div></div>
      <div class="card"><div class="k">Gerçek Kırık</div><div class="v v-bad" id="cBroken">-</div></div>
      <div class="card"><div class="k">SPA/JS Buton</div><div class="v v-warn" id="cSpa">-</div></div>
      <div class="card"><div class="k">Görsel Uyuşmazlık</div><div class="v v-bad" id="cMismatch">-</div></div>
      <div class="card"><div class="k">Oyun Giriş Hatası</div><div class="v v-bad" id="cGameErr">-</div></div>
      <div class="card"><div class="k">SMS Durumu</div><div class="v v-warn" id="cSms" style="font-size:14px">-</div></div>
    </div>

    <div class="box">
      <div class="box-h">Yönetici Özeti &amp; Serper Bulguları</div>
      <pre id="summaryOut">Henüz tarama yapılmadı.</pre>
    </div>

    <div class="box">
      <div class="box-h">Hatalı / Uyuşmayan Oyun Önizlemeleri</div>
      <div class="ss-grid" id="ssGrid"><span style="color:var(--muted);font-size:13px">Kayıt yok.</span></div>
    </div>

    <div class="grid">
      <div class="box">
        <div class="box-h">Ayrıntılı Rapor</div>
        <pre id="reportOut"></pre>
      </div>
      <div class="box">
        <div class="box-h">E-Tablolar (TSV) — A1 Hücresine Yapıştır</div>
        <pre id="tsvOut"></pre>
      </div>
    </div>
  </div>

  <script>
    async function runAudit() {
      const url = document.getElementById("siteUrl").value.trim();
      const sms_endpoint = document.getElementById("smsEndpoint").value.trim();
      const game_limit = parseInt(document.getElementById("gameLimit").value || "6", 10);
      const status = document.getElementById("status");
      if (!url) { status.textContent = "Lütfen bir site URL'si gir."; return; }
      status.textContent = "Denetim ve Serper araması çalışıyor...";
      try {
        const res = await fetch("/api/inspect", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ url, sms_endpoint, game_limit })
        });
        const raw = await res.text();
        let d;
        try {
          d = JSON.parse(raw);
        } catch (_) {
          status.textContent = `Sunucu JSON dönmedi (HTTP ${res.status}): ${raw.slice(0, 160)}`;
          return;
        }
        if (!res.ok) { status.textContent = "Hata: " + (d.error || "Tarama başarısız."); return; }

        document.getElementById("serperBadge").textContent = "Serper: " + d.serper_status;
        document.getElementById("aiBadge").textContent = "Özet: " + d.ai_mode;
        document.getElementById("cScore").textContent = d.score + "/100";
        document.getElementById("cBroken").textContent = d.counts.real_broken_links;
        document.getElementById("cSpa").textContent = d.counts.spa_buttons;
        document.getElementById("cMismatch").textContent = d.counts.mismatched_games;
        document.getElementById("cGameErr").textContent = d.counts.broken_games;
        document.getElementById("cSms").textContent = d.sms_short;
        document.getElementById("summaryOut").textContent = d.ai_summary;
        document.getElementById("reportOut").textContent = d.report;
        document.getElementById("tsvOut").textContent = d.tsv;

        const shots = d.screenshots || [];
        document.getElementById("ssGrid").innerHTML = shots.length
          ? shots.map(s => `
              <div class="ss-card">
                <img src="${s.image_url}" alt="${s.title}" onerror="this.style.opacity=0.2">
                <div style="font-weight:700;font-size:13px;margin-top:8px;color:#fca5a5">${s.title} (${s.provider})</div>
                <div style="font-size:12px;color:#9fa3ad;margin-top:4px">${s.reason}</div>
              </div>
            `).join("")
          : "<span style='color:var(--muted);font-size:13px'>Görsel-ad uyuşmazlığı veya hatalı oyun kaydı bulunamadı.</span>";

        status.textContent = `Tamamlandı (${d.elapsed_sec} sn).`;
      } catch (e) {
        status.textContent = "Bağlantı hatası: " + e;
      }
    }

    function copyBox(id) {
      const txt = document.getElementById(id).textContent.trim();
      if (!txt) return;
      navigator.clipboard.writeText(txt);
      document.getElementById("status").textContent = "Panoya kopyalandı. E-Tablolar'da A1'e Ctrl+V yap.";
    }
  </script>
</body>
</html>
"""


def tokens(text):
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    return {w for w in words if len(w) > 2 and w not in GENERIC_ICON_WORDS}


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
            return False, f"HTTP {r.status_code}"
        body = (r.text or "")[:10000].lower()
        for kw in ERROR_KEYWORDS:
            if kw in body:
                return False, f"Açılış hata ifadesi: '{kw}'"
        soup = BeautifulSoup(r.text or "", "html.parser")
        iframe = soup.find("iframe", src=True)
        if iframe:
            isrc = urljoin(r.url, iframe["src"].strip())
            icode, _, ierr = probe_url(isrc, timeout=3.5)
            if icode == 0 or icode >= 400:
                return False, f"Iframe açılmadı ({icode} {ierr})".strip()
        return True, f"OK ({r.status_code})"
    except Exception as e:
        return False, f"Bağlantı hatası: {str(e)[:60]}"


def classify_link(el, base_url):
    label = re.sub(r"\s+", " ", el.get_text(" ", strip=True))[:45] or (el.get("aria-label") or "").strip() or "İsimsiz"
    href = (el.get("href") or "").strip()
    if el.name == "button":
        if el.has_attr("disabled") or el.get("aria-disabled") == "true":
            return "broken", label, "Buton disabled", None
        return "ok", label, "Aktif", None
    if not href or href in ("#", "javascript:void(0)", "javascript:;"):
        return "spa", label, f"SPA/JS tetikleyici ({href or 'href yok'})", None
    if href.startswith(("mailto:", "tel:")):
        return "ok", label, href, None
    full = urljoin(base_url, href)
    return "probe", label, full, full


def check_sms(soup, html_text, base_url, custom_endpoint):
    target = (custom_endpoint or "").strip()
    source = "Manuel endpoint"
    if target and urlparse(target).path in ("", "/") and urlparse(target).netloc == urlparse(base_url).netloc:
        target = ""
    if not target:
        for f in soup.find_all("form"):
            act = (f.get("action") or "").strip()
            blob = (act + " " + f.get_text(" ", strip=True)).lower()
            if any(k in blob for k in ("sms", "otp", "phone", "telefon", "dogrula", "verify")):
                target = urljoin(base_url, act) if act else ""
                source = "SMS/OTP formu"
                break
    if not target:
        m = re.search(r"""["'](/[^"']*(?:sms|otp|verify-phone|send-code)[^"']*)["']""", html_text, re.I)
        if m:
            target = urljoin(base_url, m.group(1))
            source = "API ipucu"
    if not target:
        return "ENDPOINT YOK", "SMS/OTP endpoint girilmedi; sayfada açık SMS formu bulunamadı."
    try:
        r = requests.options(target, timeout=3.5, headers=HEADERS)
        code = r.status_code
        if code >= 400:
            code = requests.get(target, timeout=3.5, headers=HEADERS).status_code
        if code in (200, 204, 400, 401, 403, 405, 422):
            return "AKTİF", f"{source}: {target} (HTTP {code})"
        return "ŞÜPHELİ", f"{source}: {target} (HTTP {code})"
    except Exception as e:
        return "ERİŞİM HATASI", f"{source}: {target} ({str(e)[:60]})"


def run_serper(domain, failing_providers):
    api_key = os.environ.get("SERPER_API_KEY", "").strip()
    if not api_key:
        return "Key Yok", []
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
                notes.append(f"{q} -> {item.get('title', '')} ({item.get('link', '')})")
        except Exception as e:
            notes.append(f"{q} -> Hata: {str(e)[:60]}")
    return (f"Aktif ({ok_count}/{len(queries)})" if ok_count else "Hata"), notes


def run_ai_summary(payload):
    api_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        lines = [
            f"Hedef: {payload['url']} | Skor: {payload['score']}/100 | Serper: {payload['serper_status']}",
            f"Gerçek kırık: {payload['counts']['real_broken_links']} | SPA/JS buton (hata değil): {payload['counts']['spa_buttons']}",
            f"Görsel uyuşmazlığı: {payload['counts']['mismatched_games']} | Eksik görsel: {payload['counts']['missing_images']}",
            f"Oyun giriş hatası: {payload['counts']['broken_games']} | Hatalı sağlayıcı: {payload['counts']['failing_providers']}",
            f"SMS: {payload['sms_short']} — {payload['sms_detail']}",
        ]
        if payload["serper_notes"]:
            lines.append("Serper Notları:\n- " + "\n- ".join(payload["serper_notes"]))
        return "Serper + Kural", "\n".join(lines)

    model = os.environ.get("OPENROUTER_MODEL", "openai/gpt-4o").strip()
    try:
        r = requests.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={
                "model": model,
                "messages": [{"role": "user", "content": "Şu site denetimini Türkçe, net 3 aksiyonla özetle:\n" + payload["report"][:2800]}],
                "temperature": 0.2,
            },
            timeout=10,
        )
        r.raise_for_status()
        return f"OpenRouter ({model})", r.json()["choices"][0]["message"]["content"].strip()
    except Exception as e:
        return "Fallback", f"AI hatası ({str(e)[:60]}).\n" + payload["report"][:900]


@app.route("/")
def home():
    return render_template_string(HTML_PAGE)


@app.errorhandler(Exception)
def handle_any_error(err):
    return jsonify({"error": f"Sunucu hatası: {str(err)[:180]}"}), 500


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
        return jsonify({"error": "Site URL zorunludur."}), 400
    if not raw_url.startswith(("http://", "https://")):
        raw_url = "https://" + raw_url

    try:
        page = requests.get(raw_url, timeout=8, headers=HEADERS)
        page.raise_for_status()
    except Exception as e:
        return jsonify({"error": f"Site açılamadı: {e}"}), 400

    soup = BeautifulSoup(page.text, "html.parser")

    real_broken_links, spa_buttons = [], []
    link_targets = []
    seen_links = set()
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
                code, _, err = fut.result(timeout=1)
                if code == 0 or code >= 400:
                    real_broken_links.append((lbl, f"{u} -> HTTP {code} {err}".strip()))
            except Exception:
                pass

    missing_images, mismatched_games, broken_games, screenshots = [], [], [], []
    provider_stats = defaultdict(lambda: {"total": 0, "failed": 0, "games": []})
    seen_games = set()
    card_records = []

    cards = soup.select("[class*='game'], [class*='slot'], [data-game], [data-provider], article, .card")
    for card in cards[:120]:
        img = card.find("img")
        link = card.find("a", href=True)
        if not img and not link:
            continue
        title = (
            card.get("data-game-name") or card.get("data-title")
            or (img.get("alt") if img else "") or (img.get("title") if img else "")
            or re.sub(r"\s+", " ", card.get_text(" ", strip=True))[:45]
        ).strip()
        if not title or len(title) < 2 or title in seen_games or title.lower() in NAV_WORDS:
            continue
        seen_games.add(title)
        provider = (card.get("data-provider") or card.get("data-vendor") or "Bilinmeyen").strip()
        provider_stats[provider]["total"] += 1

        src = (img.get("src") or img.get("data-src") or img.get("data-lazy-src") or "").strip() if img else ""
        full_img = urljoin(page.url, src) if (src and not src.startswith("data:image/gif")) else ""
        g_url = urljoin(page.url, link["href"].strip()) if link else ""
        if g_url.endswith("#") or not g_url.startswith(("http://", "https://")):
            g_url = ""
        card_records.append((title, provider, bool(img), full_img, g_url))

    img_urls = sorted({r[3] for r in card_records if r[3]})[:35]
    img_status = {}
    if img_urls and (time.monotonic() - started) < max_seconds - 5:
        with ThreadPoolExecutor(max_workers=6) as ex:
            futs = {ex.submit(probe_url, u): u for u in img_urls}
            for fut in as_completed(futs, timeout=6):
                u = futs[fut]
                try:
                    code, _, err = fut.result(timeout=1)
                    img_status[u] = (code, err)
                except Exception:
                    img_status[u] = (0, "timeout")

    game_targets = []
    for title, provider, has_img, full_img, g_url in card_records:
        img_mismatch = False
        if not has_img:
            missing_images.append((title, provider, "Kartta <img> yok"))
        elif not full_img:
            missing_images.append((title, provider, "Görsel src boş"))
        else:
            code, err = img_status.get(full_img, (200, ""))
            if code == 0 or code >= 400:
                missing_images.append((title, provider, f"{full_img} (HTTP {code} {err})"))
            else:
                file_name = os.path.basename(urlparse(full_img).path)
                file_toks, title_toks = tokens(file_name), tokens(title)
                if file_toks and not file_toks.issubset(GENERIC_ICON_WORDS) and title_toks and not (title_toks & file_toks):
                    img_mismatch = True
                    mismatched_games.append((title, provider, f"Dosya '{file_name}' adıyla eşleşmiyor"))
        if g_url and len(game_targets) < game_limit:
            game_targets.append((title, provider, full_img, g_url, img_mismatch))

    if game_targets and (time.monotonic() - started) < max_seconds - 4:
        with ThreadPoolExecutor(max_workers=4) as ex:
            futs = {ex.submit(probe_game_launch, item[3]): item for item in game_targets}
            for fut in as_completed(futs, timeout=7):
                title, provider, full_img, g_url, img_mismatch = futs[fut]
                try:
                    ok, reason = fut.result(timeout=1)
                except Exception:
                    ok, reason = False, "Zaman aşımı"
                if not ok:
                    detail = f"{g_url} -> {reason}"
                    broken_games.append((title, provider, detail))
                    provider_stats[provider]["failed"] += 1
                    provider_stats[provider]["games"].append(title)
                    if full_img and len(screenshots) < 12:
                        screenshots.append({
                            "title": title, "provider": provider, "image_url": full_img,
                            "reason": ("Görsel-ad uyuşmazlığı | " if img_mismatch else "") + detail,
                        })
                elif img_mismatch and full_img and len(screenshots) < 12:
                    screenshots.append({
                        "title": title, "provider": provider, "image_url": full_img,
                        "reason": "Görsel-ad uyuşmazlığı",
                    })

    failing_providers = [
        (p, st["failed"], st["total"], ", ".join(st["games"][:4]))
        for p, st in provider_stats.items() if st["failed"] > 0
    ]

    sms_short, sms_detail = check_sms(soup, page.text, page.url, sms_ep)
    serper_status, serper_notes = run_serper(urlparse(page.url).netloc, failing_providers)

    penalty = min(
        80,
        len(real_broken_links) * 8 + len(missing_images) * 4 + len(mismatched_games) * 4
        + len(broken_games) * 7 + (10 if sms_short in ("ERİŞİM HATASI", "ŞÜPHELİ") else 0),
    )
    score = max(0, 100 - penalty)

    report_lines = [
        f"HEDEF: {page.url} (HTTP {page.status_code}) | Giriş testi: {len(game_targets)} oyun",
        f"SMS: {sms_short} — {sms_detail}",
        f"SERPER: {serper_status}",
        "",
        f"1. GERÇEK KIRIK ({len(real_broken_links)})",
        *(f"   - {l}: {d}" for l, d in real_broken_links[:25]),
        "",
        f"2. SPA/JS BUTON — HATA DEĞİL ({len(spa_buttons)})",
        *(f"   - {l}: {d}" for l, d in spa_buttons[:20]),
        "",
        f"3. EKSİK GÖRSEL ({len(missing_images)})",
        *(f"   - {g} [{p}]: {d}" for g, p, d in missing_images[:25]),
        "",
        f"4. GÖRSEL-AD UYUŞMAZLIĞI ({len(mismatched_games)})",
        *(f"   - {g} [{p}]: {d}" for g, p, d in mismatched_games[:25]),
        "",
        f"5. OYUN GİRİŞ HATALARI ({len(broken_games)})",
        *(f"   - {g} [{p}]: {d}" for g, p, d in broken_games[:25]),
        "",
        f"6. SERPER NOTLARI ({len(serper_notes)})",
        *(f"   - {n}" for n in serper_notes),
    ]

    tsv_rows = ["Öncelik\tKategori\tAd\tSağlayıcı\tDetay"]
    tsv_rows.append(f"P2\tSMS\tSMS/OTP\t-\t{sms_short} - {sms_detail}")
    for l, d in real_broken_links[:30]:
        tsv_rows.append(f"P1\tGerçek Kırık\t{l}\t-\t{d}")
    for g, p, d in missing_images[:30]:
        tsv_rows.append(f"P2\tEksik Görsel\t{g}\t{p}\t{d}")
    for g, p, d in mismatched_games[:30]:
        tsv_rows.append(f"P3\tGörsel Uyuşmazlığı\t{g}\t{p}\t{d}")
    for g, p, d in broken_games[:30]:
        tsv_rows.append(f"P1\tOyun Giriş Hatası\t{g}\t{p}\t{d}")
    for n in serper_notes:
        tsv_rows.append(f"P3\tSerper\tDurum\t-\t{n.replace(chr(9), ' ')}")

    counts = {
        "real_broken_links": len(real_broken_links),
        "spa_buttons": len(spa_buttons),
        "missing_images": len(missing_images),
        "mismatched_games": len(mismatched_games),
        "broken_games": len(broken_games),
        "failing_providers": len(failing_providers),
    }

    payload = {
        "url": page.url, "score": score, "counts": counts,
        "sms_short": sms_short, "sms_detail": sms_detail,
        "serper_status": serper_status, "serper_notes": serper_notes,
        "screenshots": screenshots, "report": "\n".join(report_lines), "tsv": "\n".join(tsv_rows),
        "elapsed_sec": round(time.monotonic() - started, 2),
    }
    ai_mode, ai_summary = run_ai_summary(payload)
    payload["ai_mode"] = ai_mode
    payload["ai_summary"] = ai_summary
    return jsonify(payload)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
