import os
import re
from collections import defaultdict
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from flask import Flask, jsonify, render_template_string, request

app = Flask(__name__)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
}

ERROR_KEYWORDS = (
    "game not available",
    "provider error",
    "maintenance",
    "under maintenance",
    "temporarily unavailable",
    "session expired",
    "launch error",
    "saglayici hatasi",
    "bakimda",
    "oyun bulunamadi",
    "access denied",
    "geo blocked",
)

HTML_PAGE = """<!doctype html>
<html lang="tr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>AI Vitrin, Oyun & SMS Denetleyici v2</title>
  <style>
    :root {
      --bg:#0b111a; --panel:#121b28; --panel-2:#0d1520; --border:#243449;
      --text:#eef4fb; --muted:#98adc4; --accent:#38bdf8; --ok:#22c55e; --warn:#f59e0b; --bad:#ef4444;
    }
    *{box-sizing:border-box}
    body{margin:0;padding:24px;font-family:Inter,Arial,sans-serif;background:var(--bg);color:var(--text)}
    .wrap{max-width:1240px;margin:0 auto;background:var(--panel);border:1px solid var(--border);border-radius:16px;padding:24px}
    .top{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap;margin-bottom:18px}
    h1{margin:0 0 6px;font-size:24px;color:var(--accent)}
    .sub{margin:0;color:var(--muted);font-size:14px}
    .badge{padding:6px 12px;border-radius:999px;font-size:12px;font-weight:700;background:#17273b;border:1px solid var(--border)}
    .inputs{display:grid;grid-template-columns:1.3fr 1fr 1fr;gap:10px;margin-bottom:12px}
    @media(max-width:900px){.inputs{grid-template-columns:1fr}}
    input{width:100%;padding:11px 13px;border-radius:10px;border:1px solid var(--border);background:var(--panel-2);color:var(--text);font-size:14px}
    .actions{display:flex;flex-wrap:wrap;gap:10px;margin-bottom:14px}
    button{border:0;border-radius:10px;padding:11px 16px;font-weight:700;cursor:pointer;font-size:14px}
    .btn-primary{background:var(--accent);color:#06131f}
    .btn-ok{background:var(--ok);color:#062111}
    .btn-ghost{background:#1c2c42;color:var(--text);border:1px solid var(--border)}
    .status{font-size:13px;color:var(--accent);min-height:20px;margin-bottom:14px}
    .cards{display:grid;grid-template-columns:repeat(6,1fr);gap:10px;margin-bottom:18px}
    @media(max-width:1050px){.cards{grid-template-columns:repeat(2,1fr)}}
    .card{background:var(--panel-2);border:1px solid var(--border);border-radius:12px;padding:12px}
    .card .k{font-size:11.5px;color:var(--muted)}
    .card .v{font-size:22px;font-weight:800;margin-top:4px}
    .v-ok{color:var(--ok)} .v-warn{color:var(--warn)} .v-bad{color:var(--bad)}
    .ai-box{background:#102033;border:1px solid #2b4a6f;border-radius:12px;padding:15px;margin-bottom:18px}
    .ai-title{font-weight:700;color:#7dd3fc;margin-bottom:8px}
    .ss-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:12px;margin-bottom:18px}
    .ss-card{background:var(--panel-2);border:1px solid #5c2b35;border-radius:12px;padding:12px}
    .ss-card img{width:100%;height:145px;object-fit:cover;border-radius:8px;background:#070b11;border:1px solid var(--border)}
    .ss-title{font-weight:700;font-size:13.5px;margin-top:8px;color:#fca5a5}
    .ss-meta{font-size:12px;color:var(--muted);margin-top:4px;line-height:1.4}
    .grid{display:grid;grid-template-columns:1.1fr 0.9fr;gap:14px}
    @media(max-width:920px){.grid{grid-template-columns:1fr}}
    .panel{background:var(--panel-2);border:1px solid var(--border);border-radius:12px;padding:14px}
    .panel-h{font-weight:700;font-size:14px;margin-bottom:10px;color:#cbd5e1}
    pre{margin:0;white-space:pre-wrap;word-break:break-word;font-size:12.5px;line-height:1.55;max-height:460px;overflow:auto}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="top">
      <div>
        <h1>AI Vitrin, Oyun &amp; SMS Denetleyici v2</h1>
        <p class="sub">SPA/JS buton ayrımı, uyuşmayan/eksik görsel SS önizlemesi, oyun giriş hatası testi, Serper doğrulama ve AI özeti.</p>
      </div>
      <div class="badge" id="aiBadge">AI Modu: Hazır</div>
    </div>

    <div class="inputs">
      <input id="siteUrl" placeholder="Site URL (örn: https://ornek-site.com)">
      <input id="smsEndpoint" placeholder="Opsiyonel SMS/OTP Endpoint">
      <input id="gameSampleCount" type="number" min="1" max="30" value="12" placeholder="Giriş testi oyun sayısı (varsayılan 12)">
    </div>

    <div class="actions">
      <button class="btn-primary" onclick="runAudit()">Tam Denetimi Başlat</button>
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
      <div class="card"><div class="k">SMS Durumu</div><div class="v" id="cSms" style="font-size:14px">-</div></div>
    </div>

    <div class="ai-box">
      <div class="ai-title">Yapay Zeka Yönetici Özeti &amp; Serper Bağlamı</div>
      <pre id="aiSummary">Henüz tarama yapılmadı.</pre>
    </div>

    <div class="panel" style="margin-bottom:18px">
      <div class="panel-h">Uyuşmayan / Hatalı Oyun Görselleri (SS / Önizleme)</div>
      <div class="ss-grid" id="ssGrid">Henüz uyuşmayan oyun görüntüsü yok.</div>
    </div>

    <div class="grid">
      <div class="panel">
        <div class="panel-h">Ayrıntılı Teknik Rapor</div>
        <pre id="reportOut"></pre>
      </div>
      <div class="panel">
        <div class="panel-h">E-Tablolar (TSV) — A1 Hücresine Yapıştır</div>
        <pre id="tsvOut"></pre>
      </div>
    </div>
  </div>

  <script>
    async function runAudit() {
      const url = document.getElementById("siteUrl").value.trim();
      const sms_endpoint = document.getElementById("smsEndpoint").value.trim();
      const game_limit = parseInt(document.getElementById("gameSampleCount").value || "12", 10);
      const status = document.getElementById("status");
      if (!url) { status.textContent = "Lütfen önce bir site URL'si gir."; return; }
      status.textContent = "Sayfa, SPA/JS butonlar, görsel eşleşmeleri, oyun girişleri ve Serper kontrolü çalışıyor...";
      try {
        const res = await fetch("/api/inspect", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ url, sms_endpoint, game_limit })
        });
        const d = await res.json();
        if (!res.ok) { status.textContent = "Hata: " + (d.error || "Tarama başarısız."); return; }

        document.getElementById("aiBadge").textContent = "AI Modu: " + (d.ai_mode || "Kural Tabanlı");
        document.getElementById("cScore").textContent = d.score + "/100";
        document.getElementById("cBroken").textContent = d.counts.real_broken_links;
        document.getElementById("cSpa").textContent = d.counts.spa_buttons;
        document.getElementById("cMismatch").textContent = d.counts.mismatched_games;
        document.getElementById("cGameErr").textContent = d.counts.broken_games;
        document.getElementById("cSms").textContent = d.sms_short;
        document.getElementById("aiSummary").textContent = d.ai_summary;
        document.getElementById("reportOut").textContent = d.report;
        document.getElementById("tsvOut").textContent = d.tsv;

        const grid = document.getElementById("ssGrid");
        const shots = d.screenshots || [];
        if (!shots.length) {
          grid.innerHTML = "<div style='color:#98adc4;font-size:13px'>Görsel-ad uyuşmazlığı veya hatalı oyun SS kaydı bulunamadı.</div>";
        } else {
          grid.innerHTML = shots.map(s => `
            <div class="ss-card">
              <img src="${s.image_url}" alt="${s.title}" onerror="this.style.opacity=0.25">
              <div class="ss-title">${s.title} (${s.provider})</div>
              <div class="ss-meta">${s.reason}</div>
            </div>
          `).join("");
        }
        status.textContent = "Tam denetim tamamlandı.";
      } catch (e) {
        status.textContent = "Bağlantı hatası: " + e;
      }
    }

    function copyBox(id) {
      const txt = document.getElementById(id).textContent.trim();
      if (!txt) return;
      navigator.clipboard.writeText(txt);
      document.getElementById("status").textContent = "Panoya kopyalandı! E-Tablolar'da A1 hücresine Ctrl+V yapabilirsin.";
    }
  </script>
</body>
</html>
"""


def slug_tokens(text):
    cleaned = re.sub(r"[^a-z0-9\s]", " ", (text or "").lower())
    stop = {"game", "slot", "img", "image", "thumb", "thumbnail", "banner", "png", "jpg", "jpeg", "webp", "cdn", "tr"}
    return {t for t in cleaned.split() if len(t) > 2 and t not in stop}


def probe_url(u, timeout=5):
    try:
        r = requests.head(u, timeout=timeout, allow_redirects=True, headers=HEADERS)
        if r.status_code in (403, 405) or r.status_code >= 400:
            r = requests.get(u, timeout=timeout + 1, allow_redirects=True, stream=True, headers=HEADERS)
        return r.status_code, r.url, ""
    except Exception as e:
        return 0, u, str(e)[:60]


def probe_game_launch(game_url, timeout=7):
    try:
        r = requests.get(game_url, timeout=timeout, allow_redirects=True, headers=HEADERS)
        body = (r.text or "")[:12000].lower()
        if r.status_code >= 400:
            return False, f"HTTP {r.status_code}"
        for kw in ERROR_KEYWORDS:
            if kw in body:
                return False, f"Açılışta hata metni: '{kw}'"
        soup = BeautifulSoup(r.text or "", "html.parser")
        iframe = soup.find("iframe", src=True)
        if iframe:
            isrc = urljoin(r.url, iframe["src"].strip())
            icode, _, ierr = probe_url(isrc, timeout=5)
            if icode == 0 or icode >= 400:
                return False, f"Iframe açılmadı ({isrc}) -> HTTP {icode} {ierr}".strip()
        return True, f"OK (HTTP {r.status_code})"
    except Exception as e:
        return False, f"Bağlantı hatası: {str(e)[:65]}"


def build_snapshot_url(target_url, fallback_img):
    api_tpl = os.environ.get("SCREENSHOT_API_URL", "").strip()
    if api_tpl:
        return api_tpl.replace("{url}", requests.utils.quote(target_url, safe=""))
    return fallback_img or ""


def classify_button_or_link(el, base_url, checked_urls):
    label = re.sub(r"\s+", " ", el.get_text(" ", strip=True))[:45] or (el.get("aria-label") or "").strip() or "İsimsiz Buton"
    href = (el.get("href") or "").strip()
    has_js_hook = bool(
        (el.get("onclick") or "").strip()
        or el.get("data-toggle")
        or el.get("data-target")
        or el.get("data-modal")
        or el.get("role") in ("button", "tab")
        or re.search(r"modal|drawer|open|login|register|nav|menu|tab|btn", " ".join(el.get("class") or []), re.I)
    )
    if el.name == "button":
        if el.has_attr("disabled") or (el.get("aria-disabled") == "true"):
            return "broken", label, "Buton pasif/disabled durumda"
        return "ok", label, "Buton aktif görünüyor"
    if not href or href in ("#", "javascript:void(0)", "javascript:;"):
        return "spa", label, f"SPA/JS tetikleyici ({href or 'href yok'}) — otomatik hata sayılmadı"
    if href.startswith(("mailto:", "tel:")):
        return "ok", label, f"İletişim bağlantısı ({href})"
    full = urljoin(base_url, href)
    if full in checked_urls or len(checked_urls) >= 35:
        return "skip", label, full
    checked_urls.add(full)
    code, _, err = probe_url(full)
    if code == 0 or code >= 400:
        return "broken", label, f"{full} -> HTTP {code} {err}".strip()
    return "ok", label, full


def check_sms(soup, html_text, base_url, custom_endpoint):
    target = custom_endpoint
    source = "Manuel endpoint"
    if not target:
        for f in soup.find_all("form"):
            act = (f.get("action") or "").strip()
            blob = (act + " " + f.get_text(" ", strip=True)).lower()
            if any(k in blob for k in ("sms", "otp", "phone", "telefon", "dogrula", "verify")):
                target = urljoin(base_url, act) if act else base_url
                source = "Sayfa formu"
                break
    if not target:
        m = re.search(r"""["'](/[^"']*(?:sms|otp|verify-phone|send-code)[^"']*)["']""", html_text, re.I)
        if m:
            target = urljoin(base_url, m.group(1))
            source = "Script/API ipucu"
    if not target:
        return "BİLİNMİYOR", "Sayfada açık SMS/OTP formu veya API yolu bulunamadı."
    try:
        r = requests.options(target, timeout=5, headers=HEADERS)
        code = r.status_code
        if code >= 400:
            rg = requests.get(target, timeout=5, headers=HEADERS)
            code = rg.status_code
        if code in (200, 204, 400, 401, 403, 405, 422):
            return "AKTİF", f"{source}: {target} (HTTP {code})"
        return "ŞÜPHELİ", f"{source}: {target} (HTTP {code})"
    except Exception as e:
        return "ERİŞİM HATASI", f"{source}: {target} ({str(e)[:60]})"


def serper_check_context(domain, failing_providers):
    api_key = os.environ.get("SERPER_API_KEY", "").strip()
    if not api_key:
        return []
    queries = [f"{domain} status OR maintenance OR error"]
    for prov, *_ in failing_providers[:2]:
        queries.append(f"{prov} game server status OR outage")
    findings = []
    for q in queries:
        try:
            r = requests.post(
                "https://google.serper.dev/search",
                headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
                json={"q": q, "num": 2},
                timeout=10,
            )
            r.raise_for_status()
            for item in (r.json().get("organic") or [])[:2]:
                findings.append(f"{q} -> {item.get('title', '')} ({item.get('link', '')})")
        except Exception as e:
            findings.append(f"{q} -> Arama hatası: {str(e)[:60]}")
    return findings


def run_ai_summary(payload):
    api_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        serper_part = "\nSerper Notları:\n- " + "\n- ".join(payload["serper_notes"]) if payload["serper_notes"] else ""
        lines = [
            f"Site: {payload['url']} | Sağlık Skoru: {payload['score']}/100",
            f"Gerçek kırık: {payload['counts']['real_broken_links']} | SPA/JS buton (hata sayılmadı): {payload['counts']['spa_buttons']}",
            f"Görsel uyuşmazlığı: {payload['counts']['mismatched_games']} | Eksik görsel: {payload['counts']['missing_images']}",
            f"Oyun giriş hatası: {payload['counts']['broken_games']} | Hatalı sağlayıcı: {payload['counts']['failing_providers']}",
            f"SMS: {payload['sms_short']} ({payload['sms_detail']})",
        ]
        return "Serper + Kural Tabanlı", "\n".join(lines) + serper_part

    model = os.environ.get("OPENROUTER_MODEL", "openai/gpt-4o").strip()
    prompt = (
        "Aşağıdaki site sağlık denetimini Türkçe, net ve operasyon odaklı özetle. "
        "SPA/JS butonların kırık sayılmadığını belirt, en kritik 3 aksiyonu yaz.\n\n"
        + payload["report"][:3500]
    )
    try:
        r = requests.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={"model": model, "messages": [{"role": "user", "content": prompt}], "temperature": 0.3},
            timeout=20,
        )
        r.raise_for_status()
        return f"OpenRouter ({model})", r.json()["choices"][0]["message"]["content"].strip()
    except Exception as e:
        return "Fallback (AI Hatası)", f"AI özeti alınamadı ({str(e)[:80]}).\n" + payload["report"][:1200]


@app.route("/")
def home():
    return render_template_string(HTML_PAGE)


@app.route("/api/inspect", methods=["POST"])
def api_inspect():
    body = request.get_json(silent=True) or {}
    raw_url = (body.get("url") or "").strip()
    sms_ep = (body.get("sms_endpoint") or "").strip()
    game_limit = max(1, min(30, int(body.get("game_limit") or 12)))
    if not raw_url:
        return jsonify({"error": "Site URL zorunludur."}), 400
    if not raw_url.startswith(("http://", "https://")):
        raw_url = "https://" + raw_url

    try:
        page = requests.get(raw_url, timeout=12, headers=HEADERS)
        page.raise_for_status()
    except Exception as e:
        return jsonify({"error": f"Site açılamadı: {e}"}), 400

    soup = BeautifulSoup(page.text, "html.parser")
    checked_urls = set()

    real_broken_links = []
    spa_buttons = []
    for el in soup.find_all(["a", "button"])[:180]:
        kind, label, detail = classify_button_or_link(el, page.url, checked_urls)
        if kind == "broken":
            real_broken_links.append((label, detail))
        elif kind == "spa":
            spa_buttons.append((label, detail))

    missing_images = []
    mismatched_games = []
    broken_games = []
    screenshots = []
    provider_stats = defaultdict(lambda: {"total": 0, "failed": 0, "games": []})
    tested_games = 0

    cards = soup.select("[class*='game'], [class*='slot'], [data-game], [data-provider], article, .card")
    seen_games = set()
    for card in cards[:140]:
        img = card.find("img")
        link = card.find("a", href=True)
        if not img and not link:
            continue

        title = (
            card.get("data-game-name")
            or card.get("data-title")
            or (img.get("alt") if img else "")
            or (img.get("title") if img else "")
            or re.sub(r"\s+", " ", card.get_text(" ", strip=True))[:45]
        ).strip()
        if not title or len(title) < 2 or title in seen_games:
            continue
        seen_games.add(title)

        provider = (card.get("data-provider") or card.get("data-vendor") or "Bilinmeyen Sağlayıcı").strip()
        provider_stats[provider]["total"] += 1

        full_img = ""
        img_mismatch = False
        if not img:
            missing_images.append((title, provider, "Kartta <img> bulunamadı"))
        else:
            src = (img.get("src") or img.get("data-src") or img.get("data-lazy-src") or "").strip()
            if not src or src.startswith("data:image/gif"):
                missing_images.append((title, provider, "Görsel src boş veya placeholder"))
            else:
                full_img = urljoin(page.url, src)
                code, _, err = probe_url(full_img)
                if code == 0 or code >= 400:
                    missing_images.append((title, provider, f"{full_img} (HTTP {code} {err})"))
                else:
                    file_name = os.path.basename(urlparse(full_img).path)
                    t_tok, f_tok = slug_tokens(title), slug_tokens(file_name)
                    if t_tok and f_tok and len(f_tok) >= 2 and not (t_tok & f_tok):
                        img_mismatch = True
                        mismatched_games.append((title, provider, f"Dosya '{file_name}' adıyla eşleşmiyor"))

        game_failed = False
        game_reason = ""
        g_url = ""
        if link and tested_games < game_limit:
            g_url = urljoin(page.url, link["href"].strip())
            if g_url.startswith(("http://", "https://")) and not g_url.endswith("#"):
                tested_games += 1
                ok, reason = probe_game_launch(g_url)
                if not ok:
                    game_failed = True
                    game_reason = f"{g_url} -> {reason}"
                    broken_games.append((title, provider, game_reason))
                    provider_stats[provider]["failed"] += 1
                    provider_stats[provider]["games"].append(title)

        if (img_mismatch or game_failed) and len(screenshots) < 12:
            snap = build_snapshot_url(g_url or page.url, full_img)
            if snap:
                reasons = []
                if img_mismatch:
                    reasons.append("Görsel-ad uyuşmazlığı")
                if game_failed:
                    reasons.append(game_reason)
                screenshots.append({
                    "title": title,
                    "provider": provider,
                    "image_url": snap,
                    "reason": " | ".join(reasons),
                })

    failing_providers = [
        (p, st["failed"], st["total"], ", ".join(st["games"][:4]))
        for p, st in provider_stats.items()
        if st["failed"] > 0
    ]

    sms_short, sms_detail = check_sms(soup, page.text, page.url, sms_ep)
    serper_notes = serper_check_context(urlparse(page.url).netloc, failing_providers)

    penalty = min(
        80,
        len(real_broken_links) * 8
        + len(missing_images) * 4
        + len(mismatched_games) * 5
        + len(broken_games) * 7
        + (10 if sms_short in ("ERİŞİM HATASI", "ŞÜPHELİ") else 0),
    )
    score = max(0, 100 - penalty)

    report_lines = [
        f"HEDEF: {page.url} (HTTP {page.status_code}) | Giriş Testi: {tested_games} oyun",
        f"SMS: {sms_short} — {sms_detail}",
        "",
        f"1. GERÇEK KIRIK BAĞLANTILAR ({len(real_broken_links)})",
        *(f"   - {lbl}: {det}" for lbl, det in real_broken_links[:25]),
        "",
        f"2. SPA / JS BUTONLAR — OTOMATİK HATA SAYILMADI ({len(spa_buttons)})",
        *(f"   - {lbl}: {det}" for lbl, det in spa_buttons[:20]),
        "",
        f"3. EKSİK / BOZUK OYUN GÖRSELLERİ ({len(missing_images)})",
        *(f"   - {g} [{p}]: {det}" for g, p, det in missing_images[:25]),
        "",
        f"4. GÖRSEL-OYUN ADI UYUŞMAZLIĞI ({len(mismatched_games)})",
        *(f"   - {g} [{p}]: {det}" for g, p, det in mismatched_games[:25]),
        "",
        f"5. OYUN GİRİŞ HATALARI & SAĞLAYICILAR ({len(broken_games)} oyun / {len(failing_providers)} sağlayıcı)",
        *(f"   - {g} [{p}]: {det}" for g, p, det in broken_games[:25]),
        *(f"   - SAĞLAYICI {p}: {f}/{tot} hatalı ({ex})" for p, f, tot, ex in failing_providers),
        "",
        f"6. SERPER DURUM NOTLARI ({len(serper_notes)})",
        *(f"   - {n}" for n in serper_notes),
    ]

    tsv_rows = ["Kategori\tAd / Öğe\tSağlayıcı\tDurum / Detay"]
    tsv_rows.append(f"SMS\tSMS/OTP\t-\t{sms_short} - {sms_detail}")
    for lbl, det in real_broken_links[:30]:
        tsv_rows.append(f"Gerçek Kırık\t{lbl}\t-\t{det}")
    for g, p, det in missing_images[:30]:
        tsv_rows.append(f"Eksik Görsel\t{g}\t{p}\t{det}")
    for g, p, det in mismatched_games[:30]:
        tsv_rows.append(f"Görsel Uyuşmazlığı\t{g}\t{p}\t{det}")
    for g, p, det in broken_games[:30]:
        tsv_rows.append(f"Oyun Giriş Hatası\t{g}\t{p}\t{det}")
    for p, f, tot, ex in failing_providers:
        tsv_rows.append(f"Hatalı Sağlayıcı\t{p}\t{p}\t{f}/{tot} ({ex})")
    for n in serper_notes:
        tsv_rows.append(f"Serper Notu\tDurum\t-\t{n.replace(chr(9), ' ')}")

    counts = {
        "real_broken_links": len(real_broken_links),
        "spa_buttons": len(spa_buttons),
        "missing_images": len(missing_images),
        "mismatched_games": len(mismatched_games),
        "broken_games": len(broken_games),
        "failing_providers": len(failing_providers),
    }

    payload = {
        "url": page.url,
        "score": score,
        "counts": counts,
        "sms_short": sms_short,
        "sms_detail": sms_detail,
        "serper_notes": serper_notes,
        "screenshots": screenshots,
        "report": "\n".join(report_lines),
        "tsv": "\n".join(tsv_rows),
    }
    ai_mode, ai_summary = run_ai_summary(payload)
    payload["ai_mode"] = ai_mode
    payload["ai_summary"] = ai_summary
    return jsonify(payload)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
