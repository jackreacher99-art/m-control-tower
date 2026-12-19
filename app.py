import os
import re
from collections import defaultdict
from urllib.parse import urljoin, urlparse
import requests
from bs4 import BeautifulSoup
from flask import Flask, request, jsonify, render_template_string

app = Flask(__name__)

HTML_PAGE = """<!doctype html>
<html lang="tr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Oyun, Sağlayıcı, Buton & SMS Sağlık Denetleyici</title>
  <style>
    body{font-family:Arial,sans-serif;background:#0b1017;color:#eef2f7;margin:0;padding:24px}
    .wrap{max-width:1040px;margin:0 auto;background:#131b26;border:1px solid #263447;border-radius:12px;padding:24px}
    h1{margin:0 0 8px;font-size:22px;color:#38bdf8}
    p{color:#9fb0c5;margin:0 0 16px;font-size:14px}
    .row{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-bottom:10px}
    @media(max-width:760px){.row{grid-template-columns:1fr}}
    input{width:100%;box-sizing:border-box;background:#0b1017;color:#eef2f7;border:1px solid #2c3d52;border-radius:8px;padding:11px;font-size:14px}
    button{background:#38bdf8;color:#0b1017;border:0;border-radius:8px;padding:11px 18px;font-weight:700;cursor:pointer;margin-right:8px}
    button.alt{background:#22c55e;color:#071b10}
    pre{background:#0b1017;border:1px solid #263447;border-radius:8px;padding:14px;white-space:pre-wrap;font-size:13px;line-height:1.5;max-height:460px;overflow:auto}
    .grid{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-top:16px}
    @media(max-width:860px){.grid{grid-template-columns:1fr}}
  </style>
</head>
<body>
  <div class="wrap">
    <h1>Oyun, Sağlayıcı, Buton & SMS Sağlık Denetleyici</h1>
    <p>Bozuk butonlar, eksik oyun görselleri, görsel-oyun adı uyuşmazlıkları, hata veren oyunlar/sağlayıcılar ve SMS sistemi durumunu tek ekranda tarar.</p>
    <div class="row">
      <input id="siteUrl" placeholder="Site URL (örn: https://ornek-site.com)">
      <input id="smsEndpoint" placeholder="Opsiyonel SMS/OTP Test Endpoint (örn: https://ornek-site.com/api/sms/send)">
    </div>
    <button onclick="runCheck()">Taramayı Başlat</button>
    <button class="alt" onclick="copyTsv()">E-Tabloya (Sheets) Kopyala</button>
    <div id="status" style="margin-top:10px;color:#38bdf8;font-size:13px"></div>
    <div class="grid">
      <div><strong>Detaylı Denetim Raporu</strong><pre id="report"></pre></div>
      <div><strong>E-Tablolar (TSV) Çıktısı</strong><pre id="tsv"></pre></div>
    </div>
  </div>
  <script>
    async function runCheck(){
      const url = document.getElementById("siteUrl").value.trim();
      const sms_endpoint = document.getElementById("smsEndpoint").value.trim();
      const st = document.getElementById("status");
      if(!url){ st.textContent = "Lütfen site URL'sini gir."; return; }
      st.textContent = "Butonlar, oyun görselleri, sağlayıcılar ve SMS sistemi kontrol ediliyor...";
      const r = await fetch("/api/inspect", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({url, sms_endpoint})
      });
      const d = await r.json();
      if(!r.ok){ st.textContent = "Hata: " + (d.error || "Tarama başarısız."); return; }
      document.getElementById("report").textContent = d.report;
      document.getElementById("tsv").textContent = d.tsv;
      st.textContent = "Tarama tamamlandı.";
    }
    function copyTsv(){
      const t = document.getElementById("tsv").textContent.trim();
      if(!t) return;
      navigator.clipboard.writeText(t);
      document.getElementById("status").textContent = "TSV panoya kopyalandı! E-Tablolar'da A1 hücresine Ctrl+V yapabilirsin.";
    }
  </script>
</body>
</html>
"""

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; GameOpsAuditor/1.0)"}


def slug_tokens(text):
    cleaned = re.sub(r"[^a-z0-9\s]", " ", (text or "").lower())
    stop = {"game", "slot", "img", "image", "thumb", "thumbnail", "banner", "png", "jpg", "jpeg", "webp", "the", "of"}
    return {t for t in cleaned.split() if len(t) > 2 and t not in stop}


def probe_url(u, timeout=5):
    try:
        r = requests.head(u, timeout=timeout, allow_redirects=True, headers=HEADERS)
        if r.status_code in (403, 405) or r.status_code >= 400:
            r = requests.get(u, timeout=timeout + 1, allow_redirects=True, stream=True, headers=HEADERS)
        return r.status_code, ""
    except Exception as e:
        return 0, str(e)[:60]


def check_sms_system(soup, base_url, custom_endpoint):
    target = custom_endpoint
    detected_from = "Manuel girilen SMS endpoint"
    if not target:
        for f in soup.find_all("form"):
            act = (f.get("action") or "").lower()
            txt = f.get_text(" ", strip=True).lower()
            if any(k in act or k in txt for k in ("sms", "otp", "verify", "phone", "telefon", "dogrula")):
                target = urljoin(base_url, f.get("action") or base_url)
                detected_from = "Sayfa formundan otomatik algılandı"
                break
    if not target:
        for tag in soup.find_all(["a", "button"]):
            txt = tag.get_text(" ", strip=True).lower()
            href = (tag.get("href") or "").lower()
            if any(k in txt or k in href for k in ("sms", "otp", "telefon doğrula", "kod gönder")):
                target = urljoin(base_url, tag.get("href")) if tag.get("href") and not tag.get("href").startswith("#") else base_url
                detected_from = "Sayfa butonu/bağlantısından algılandı"
                break

    if not target:
        return "BELİRSİZ", "Sayfada doğrudan SMS/OTP uç noktası veya formu bulunamadı; manuel SMS endpoint girerek test edilebilir."

    try:
        r = requests.options(target, timeout=6, headers=HEADERS)
        if r.status_code < 400:
            return "AKTİF (HTTP " + str(r.status_code) + ")", f"{detected_from}: {target}"
        r_get = requests.get(target, timeout=6, headers=HEADERS)
        if r_get.status_code in (200, 400, 401, 405, 422):
            return "AKTİF / ERİŞİLEBİLİR (HTTP " + str(r_get.status_code) + ")", f"{detected_from}: {target}"
        return "HATA / PASİF (HTTP " + str(r_get.status_code) + ")", f"{detected_from}: {target}"
    except Exception as e:
        return "ERİŞİM HATASI", f"{target} -> {str(e)[:70]}"


@app.route("/")
def index():
    return render_template_string(HTML_PAGE)


@app.route("/api/inspect", methods=["POST"])
def api_inspect():
    body = request.get_json(silent=True) or {}
    raw_url = (body.get("url") or "").strip()
    sms_ep = (body.get("sms_endpoint") or "").strip()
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

    # 1. Bozuk / çalışmayan butonlar ve linkler
    broken_buttons = []
    checked_urls = set()
    for el in soup.find_all(["a", "button"]):
        label = re.sub(r"\s+", " ", el.get_text(" ", strip=True))[:45] or el.get("aria-label") or "İsimsiz Buton"
        if el.name == "button":
            onclick = (el.get("onclick") or "").strip()
            disabled = el.has_attr("disabled")
            if disabled or (not onclick and el.get("type") not in ("submit", "button") and not el.find_parent("form")):
                broken_buttons.append((label, "Tıklama/yönlendirme aksiyonu eksik veya pasif"))
            continue

        href = (el.get("href") or "").strip()
        if not href or href in ("#", "javascript:void(0)", "javascript:;"):
            broken_buttons.append((label, f"Boş/ölü bağlantı ({href or 'href yok'})"))
            continue
        if href.startswith(("mailto:", "tel:")):
            continue
        full = urljoin(page.url, href)
        if full in checked_urls or len(checked_urls) >= 35:
            continue
        checked_urls.add(full)
        code, err = probe_url(full)
        if code == 0 or code >= 400:
            broken_buttons.append((label, f"{full} -> HTTP {code} {err}".strip()))

    # 2, 3, 4. Oyun kartları: Eksik görsel, görsel-oyun adı uyuşmazlığı, hata alınan oyunlar & sağlayıcılar
    missing_game_imgs = []
    mismatched_games = []
    broken_games = []
    provider_stats = defaultdict(lambda: {"total": 0, "failed": 0, "games": []})

    candidates = soup.select("[class*='game'], [class*='slot'], [data-game], [data-provider], article, .card")
    if not candidates:
        candidates = soup.find_all("div")

    seen_cards = set()
    for card in candidates[:120]:
        img = card.find("img")
        link = card.find("a", href=True)
        if not img and not link:
            continue

        title = (
            card.get("data-game-name")
            or card.get("data-title")
            or (img.get("alt") if img else "")
            or (img.get("title") if img else "")
            or (link.get("title") if link else "")
            or re.sub(r"\s+", " ", card.get_text(" ", strip=True))[:45]
        ).strip()
        if not title or len(title) < 2 or title in seen_cards:
            continue
        seen_cards.add(title)

        provider = (
            card.get("data-provider")
            or card.get("data-vendor")
            or card.get("data-studio")
            or "Bilinmeyen Sağlayıcı"
        ).strip()
        provider_stats[provider]["total"] += 1

        # Eksik / kırık oyun görseli
        if not img:
            missing_game_imgs.append((title, provider, "Kart içinde <img> etiketi yok"))
        else:
            src = (img.get("src") or img.get("data-src") or img.get("data-lazy-src") or "").strip()
            if not src or src.startswith("data:image/gif"):
                missing_game_imgs.append((title, provider, "Görsel kaynağı (src) boş veya placeholder"))
            else:
                full_img = urljoin(page.url, src)
                icode, ierr = probe_url(full_img)
                if icode == 0 or icode >= 400:
                    missing_game_imgs.append((title, provider, f"Görsel yüklenemiyor: {full_img} (HTTP {icode} {ierr})"))
                else:
                    # Görsel dosya adı ile oyun adı uyuşma kontrolü
                    file_part = os.path.basename(urlparse(full_img).path)
                    t_tok = slug_tokens(title)
                    f_tok = slug_tokens(file_part)
                    if t_tok and f_tok and len(f_tok) >= 2 and not (t_tok & f_tok):
                        mismatched_games.append((title, provider, f"Görsel dosyası ({file_part}) oyun adıyla eşleşmiyor"))

        # Hata alınan oyun & sağlayıcı kontrolü
        if link:
            g_url = urljoin(page.url, link["href"].strip())
            if g_url.startswith(("http://", "https://")) and len(checked_urls) < 60:
                checked_urls.add(g_url)
                gcode, gerr = probe_url(g_url)
                if gcode == 0 or gcode >= 400:
                    broken_games.append((title, provider, f"{g_url} -> HTTP {gcode} {gerr}".strip()))
                    provider_stats[provider]["failed"] += 1
                    provider_stats[provider]["games"].append(title)

    failing_providers = [
        (prov, st["failed"], st["total"], ", ".join(st["games"][:5]))
        for prov, st in provider_stats.items()
        if st["failed"] > 0
    ]

    # 5. SMS sistemi durumu
    sms_status, sms_detail = check_sms_system(soup, page.url, sms_ep)

    report_lines = [
        f"TARANAN SİTE: {page.url}",
        "=" * 60,
        f"1. SMS SİSTEMİ DURUMU: {sms_status}",
        f"   Detay: {sms_detail}",
        "",
        f"2. BOZUK / ÇALIŞMAYAN BUTONLAR ({len(broken_buttons)} adet)",
        *(f"   - [{lbl}] -> {reason}" for lbl, reason in broken_buttons[:25]),
        "",
        f"3. EKSİK / KIRIK OYUN GÖRSELLERİ ({len(missing_game_imgs)} adet)",
        *(f"   - {g} ({p}) -> {reason}" for g, p, reason in missing_game_imgs[:25]),
        "",
        f"4. GÖRSEL İLE OYUN ADI UYUŞMAZLIĞI ({len(mismatched_games)} adet)",
        *(f"   - {g} ({p}) -> {reason}" for g, p, reason in mismatched_games[:25]),
        "",
        f"5. HATA ALINAN OYUNLAR ({len(broken_games)} adet)",
        *(f"   - {g} ({p}) -> {reason}" for g, p, reason in broken_games[:25]),
        "",
        f"6. HATA VEREN SAĞLAYICILAR ({len(failing_providers)} sağlayıcı)",
        *(f"   - {p}: {f}/{tot} oyun hatalı (Örnek: {gs})" for p, f, tot, gs in failing_providers),
    ]

    tsv_rows = ["Kategori\tOyun / Buton / Sağlayıcı\tSağlayıcı\tDurum / Detay"]
    tsv_rows.append(f"SMS Sistemi\tSMS / OTP\t-\t{sms_status} - {sms_detail}")
    for lbl, reason in broken_buttons[:30]:
        tsv_rows.append(f"Bozuk Buton\t{lbl}\t-\t{reason}")
    for g, p, reason in missing_game_imgs[:30]:
        tsv_rows.append(f"Eksik Görsel\t{g}\t{p}\t{reason}")
    for g, p, reason in mismatched_games[:30]:
        tsv_rows.append(f"Görsel-Ad Uyuşmazlığı\t{g}\t{p}\t{reason}")
    for g, p, reason in broken_games[:30]:
        tsv_rows.append(f"Hatalı Oyun\t{g}\t{p}\t{reason}")
    for p, f, tot, gs in failing_providers:
        tsv_rows.append(f"Hatalı Sağlayıcı\t{p}\t{p}\t{f}/{tot} oyun hatalı ({gs})")

    return jsonify({
        "report": "\n".join(report_lines),
        "tsv": "\n".join(tsv_rows),
    })


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
