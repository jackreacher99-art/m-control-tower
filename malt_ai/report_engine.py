# -*- coding: utf-8 -*-
"""Malt AI Report Engine 2.0 - UTF-8 uyumlu çok formatlı rapor oluşturucu."""

import csv
import datetime
import html
import io
import json
from typing import Any, Dict, List, Optional

REPORT_TEMPLATES = (
    "Executive Report",
    "Technical Report",
    "Security Report",
    "Visual Audit Report",
    "Comparison Report",
    "Deep Research Report",
    "Minimal Report",
    "Premium Intelligence Report",
)


def _normalize_template(template: Optional[str]) -> str:
    tpl = (template or "").strip()
    return tpl if tpl in REPORT_TEMPLATES else "Executive Report"


def render_csv_bom(
    rows: List[Dict[str, Any]],
    fieldnames: Optional[List[str]] = None,
) -> bytes:
    """Excel uyumlu UTF-8 BOM (utf-8-sig) CSV baytları üretir."""
    clean_rows = [r for r in (rows or []) if isinstance(r, dict)]
    if fieldnames:
        cols = list(fieldnames)
    elif clean_rows:
        seen: List[str] = []
        for r in clean_rows:
            for k in r.keys():
                ks = str(k)
                if ks not in seen:
                    seen.append(ks)
        cols = seen
    else:
        cols = ["heading", "body"]

    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore", lineterminator="\r\n")
    writer.writeheader()
    for row in clean_rows:
        writer.writerow(
            {
                col: ("" if row.get(col) is None else str(row.get(col)))
                for col in cols
            }
        )
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def render_markdown_report(
    title: str,
    template: str,
    sections: List[Dict[str, str]],
    *,
    agent: str = "Reporting Agent",
) -> str:
    """UTF-8 Markdown rapor metni üretir."""
    tpl = _normalize_template(template)
    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    clean_title = (title or "Malt AI Raporu").strip()
    clean_agent = (agent or "Reporting Agent").strip()

    lines = [
        f"# {clean_title}",
        "",
        f"- **Şablon:** {tpl}",
        f"- **Oluşturulma:** {ts}",
        f"- **Agent:** {clean_agent}",
        "",
        "## İçindekiler",
        "",
    ]
    clean_sections = [s for s in (sections or []) if isinstance(s, dict)]
    if not clean_sections:
        clean_sections = [{"heading": "Özet", "body": "İçerik bulunmuyor."}]

    for idx, sec in enumerate(clean_sections, 1):
        heading = (sec.get("heading") or f"Bölüm {idx}").strip()
        lines.append(f"{idx}. {heading}")
    lines.append("")

    for sec in clean_sections:
        heading = (sec.get("heading") or "Bölüm").strip()
        body = str(sec.get("body") or "").strip()
        lines.append(f"## {heading}")
        lines.append("")
        lines.append(body)
        lines.append("")

    return "\n".join(lines).strip() + "\n"


def render_html_report(
    title: str,
    template: str,
    sections: List[Dict[str, str]],
    *,
    theme: str = "dark",
    agent: str = "Reporting Agent",
) -> str:
    """UTF-8 charset tanımlı, yazdırma ve önizleme uyumlu HTML rapor üretir."""
    tpl = _normalize_template(template)
    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    is_light = (theme or "dark").strip().lower() == "light"

    bg = "#F6F7F9" if is_light else "#090A0D"
    card = "#FFFFFF" if is_light else "#111318"
    fg = "#14171C" if is_light else "#F1F2F4"
    mute = "#556070" if is_light else "#9298A5"
    line = "rgba(154,122,58,.32)" if is_light else "rgba(198,166,106,.28)"
    accent = "#9A7A3A" if is_light else "#E1C58B"

    clean_sections = [s for s in (sections or []) if isinstance(s, dict)]
    if not clean_sections:
        clean_sections = [{"heading": "Özet", "body": "İçerik bulunmuyor."}]

    toc_items = "".join(
        f"<li><a href='#sec-{i}'>{html.escape((s.get('heading') or f'Bölüm {i}').strip())}</a></li>"
        for i, s in enumerate(clean_sections, 1)
    )
    sec_blocks = []
    for i, s in enumerate(clean_sections, 1):
        heading = html.escape((s.get("heading") or f"Bölüm {i}").strip())
        body = html.escape(str(s.get("body") or "").strip()).replace("\n", "<br>")
        sec_blocks.append(
            f"<section id='sec-{i}' class='sec'><h2>{i}. {heading}</h2><p>{body}</p></section>"
        )

    return (
        "<!doctype html><html lang='tr'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{html.escape((title or 'Malt AI Raporu').strip())}</title>"
        "<style>"
        f"*{{box-sizing:border-box}}body{{margin:0;padding:28px;background:{bg};color:{fg};font:15px/1.65 'Inter','Segoe UI',Arial,sans-serif}}"
        f".wrap{{max-width:960px;margin:0 auto;background:{card};border:1px solid {line};border-radius:16px;padding:32px}}"
        f".eyebrow{{font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:{accent};font-weight:700}}"
        f"h1{{margin:6px 0 10px;font-size:26px;line-height:1.25}}h2{{margin:0 0 8px;font-size:18px;color:{accent}}}"
        f".meta{{display:flex;flex-wrap:wrap;gap:14px;color:{mute};font-size:13px;padding-bottom:18px;border-bottom:1px solid {line}}}"
        f".toc{{margin:20px 0;padding:14px 18px;border-radius:12px;border:1px solid {line}}}"
        f".toc ul{{margin:6px 0 0;padding-left:20px}}.toc a{{color:{fg};text-decoration:none}}"
        f".sec{{margin:22px 0;padding-bottom:16px;border-bottom:1px solid {line}}}.sec:last-of-type{{border-bottom:0}}"
        f"footer{{margin-top:20px;color:{mute};font-size:12px;display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px}}"
        "@media print{body{background:#fff;color:#111;padding:0}.wrap{border:0;box-shadow:none}}"
        "</style></head><body><article class='wrap'>"
        "<div class='eyebrow'>Malt AI · Control Tower</div>"
        f"<h1>{html.escape((title or 'Malt AI Raporu').strip())}</h1>"
        f"<div class='meta'><span>Şablon: <strong>{html.escape(tpl)}</strong></span>"
        f"<span>Agent: <strong>{html.escape((agent or 'Reporting Agent').strip())}</strong></span>"
        f"<span>Tarih: <strong>{html.escape(ts)}</strong></span></div>"
        f"<nav class='toc'><strong>İçindekiler</strong><ul>{toc_items}</ul></nav>"
        + "".join(sec_blocks)
        + f"<footer><span>Malt AI Report Engine 2.0</span><span>Tema: {html.escape('light' if is_light else 'dark')}</span></footer>"
        "</article></body></html>"
    )


def render_json_report(
    title: str,
    template: str,
    payload: Dict[str, Any],
) -> str:
    """Unicode karakterleri koruyan yapılandırılmış JSON rapor üretir."""
    doc = {
        "title": (title or "Malt AI Raporu").strip(),
        "template": _normalize_template(template),
        "encoding": "utf-8",
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "data": payload if isinstance(payload, dict) else {"value": payload},
    }
    return json.dumps(doc, ensure_ascii=False, indent=2)
