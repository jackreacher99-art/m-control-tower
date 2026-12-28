# -*- coding: utf-8 -*-
"""Malt AI Report Engine 2.0 - UTF-8 uyumlu rapor oluşturucu."""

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


def render_csv_bom(rows: List[Dict[str, Any]], fieldnames: Optional[List[str]] = None) -> bytes:
    cols = fieldnames or (list(rows[0].keys()) if rows else ["title", "status", "confidence"])
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: ("" if row.get(k) is None else str(row.get(k))) for k in cols})
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def render_markdown_report(title: str, template: str, sections: List[Dict[str, str]], *, agent: str = "Reporting Agent") -> str:
    tpl = template if template in REPORT_TEMPLATES else "Executive Report"
    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = [f"# {title}", "", f"- **Şablon:** {tpl}", f"- **Tarih:** {ts}", f"- **Agent:** {agent}", ""]
    for sec in sections:
        lines.append(f"## {sec.get('heading', 'Bölüm')}")
        lines.append("")
        lines.append(sec.get("body", ""))
        lines.append("")
    return "\n".join(lines).strip() + "\n"


def render_html_report(title: str, template: str, sections: List[Dict[str, str]], *, theme: str = "dark") -> str:
    tpl = template if template in REPORT_TEMPLATES else "Executive Report"
    bg, fg, card = ("#090A0D", "#F1F2F4", "#111318") if theme == "dark" else ("#FFFFFF", "#14171C", "#F6F7F9")
    body_html = []
    for sec in sections:
        body_html.append(
            f"<section class='sec'><h2>{html.escape(sec.get('heading', 'Bölüm'))}</h2>"
            f"<p>{html.escape(sec.get('body', '')).replace(chr(10), '<br>')}</p></section>"
        )
    return (
        "<!doctype html><html lang='tr'><head><meta charset='utf-8'>"
        f"<title>{html.escape(title)}</title>"
        "<style>"
        f"body{{margin:0;padding:32px;background:{bg};color:{fg};font:15px/1.6 'Inter',Arial,sans-serif}}"
        f".card{{max-width:920px;margin:0 auto;background:{card};border:1px solid rgba(198,166,106,.35);border-radius:14px;padding:28px}}"
        ".meta{color:#9298A5;font-size:13px;margin-bottom:20px}.sec{{margin:20px 0}}"
        "</style></head><body><main class='card'>"
        f"<h1>{html.escape(title)}</h1><div class='meta'>Şablon: {html.escape(tpl)}</div>"
        + "".join(body_html)
        + "</main></body></html>"
    )


def render_json_report(title: str, template: str, payload: Dict[str, Any]) -> str:
    doc = {
        "title": title,
        "template": template if template in REPORT_TEMPLATES else "Executive Report",
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "data": payload,
    }
    return json.dumps(doc, ensure_ascii=False, indent=2)
