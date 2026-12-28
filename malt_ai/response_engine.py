# -*- coding: utf-8 -*-
"""Malt AI Response Engine 3.0 - Stil, yapı ve güvenli HTML/Markdown biçimlendirme."""

import html
import re
from dataclasses import dataclass
from typing import Dict, List, Optional

RESPONSE_STYLES = (
    "Professional",
    "Executive",
    "Technical",
    "Analytical",
    "Concise",
    "Detailed",
    "Intelligence",
    "Premium",
)


@dataclass
class FormattedResponse:
    style: str
    plain_text: str
    html_fragment: str
    sections: List[Dict[str, str]]
    confidence_note: str


def normalize_style(style: Optional[str]) -> str:
    val = (style or "").strip().title()
    return val if val in RESPONSE_STYLES else "Professional"


def _strip_raw_heading_markers(text: str) -> str:
    lines = []
    for line in (text or "").splitlines():
        cleaned = re.sub(r"^\s{0,3}#{1,6}\s+", "", line)
        lines.append(cleaned)
    return "\n".join(lines)


def format_markdown_safe(text: str) -> str:
    """Ham Markdown işaretlerini güvenli HTML'e çevirir; güvenli olmayan şemaları engeller."""
    src = _strip_raw_heading_markers(text or "")
    parts = re.split(r"(```[\s\S]*?```)", src)
    out: List[str] = []
    for part in parts:
        if part.startswith("```"):
            lang_match = re.match(r"^```([a-zA-Z0-9_-]*)\n?", part)
            lang = html.escape(lang_match.group(1) if lang_match else "")
            code = re.sub(r"^```[^\n]*\n?", "", part)
            code = re.sub(r"```$", "", code)
            out.append(f"<pre class='m3-code' data-lang='{lang}'><code>{html.escape(code)}</code></pre>")
            continue

        escaped = html.escape(part)
        escaped = re.sub(r"\*\*([^*\n]+)\*\*", r"<strong>\1</strong>", escaped)
        escaped = re.sub(r"`([^`\n]+)`", r"<code class='m3-inline'>\1</code>", escaped)
        escaped = re.sub(
            r"\[([^\]]+)\]\((https?://[^\s)]+|/assistant/[^\s)]+)\)",
            r"<a class='m3-link' href='\2' target='_blank' rel='noopener noreferrer'>\1</a>",
            escaped,
        )
        escaped = escaped.replace("\n", "<br>")
        out.append(f"<div class='m3-prose'>{escaped}</div>")
    return "".join(out)


def build_response_payload(
    raw_text: str,
    *,
    style: Optional[str] = None,
    confidence: Optional[float] = None,
    findings: Optional[List[Dict[str, str]]] = None,
) -> FormattedResponse:
    st = normalize_style(style)
    clean_text = (raw_text or "").strip()
    if confidence is None:
        conf_note = "Güven seviyesi: analiz kanıtına bağlı (ayrıca doğrulanmadı)."
    else:
        pct = max(0, min(100, int(round(float(confidence) * 100))))
        conf_note = f"Güven seviyesi: %{pct} (kanıt kaydı gerekli)."

    cards_html = ""
    if findings:
        cards = []
        for f in findings[:20]:
            title = html.escape(str(f.get("card_title") or f.get("title") or "Bulgu"))
            ocr = html.escape(str(f.get("ocr_text") or "-"))
            sev = html.escape(str(f.get("severity") or "Medium"))
            reason = html.escape(str(f.get("reason") or ""))
            cards.append(
                "<div class='m3-finding'>"
                f"<div class='m3-finding-hd'><strong>{title}</strong><span>{sev}</span></div>"
                f"<div class='m3-finding-meta'>OCR: <code>{ocr}</code> · Durum: Doğrulama bekliyor</div>"
                f"<p>{reason}</p></div>"
            )
        cards_html = "<div class='m3-findings'>" + "".join(cards) + "</div>"

    html_fragment = (
        f"<article class='m3-card' data-style='{html.escape(st)}'>"
        f"<div class='m3-badge'>{html.escape(st)} · {html.escape(conf_note)}</div>"
        f"{format_markdown_safe(clean_text)}"
        f"{cards_html}</article>"
    )
    sections = [{"heading": st, "body": clean_text}]
    return FormattedResponse(
        style=st,
        plain_text=clean_text,
        html_fragment=html_fragment,
        sections=sections,
        confidence_note=conf_note,
    )
