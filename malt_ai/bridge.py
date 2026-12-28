# -*- coding: utf-8 -*-
"""Malt AI modüler genişletme paketi için geriye dönük uyumlu Flask köprüsü."""

import base64
from flask import Blueprint, jsonify, request

ext_bp = Blueprint("malt_ai_ext", __name__)


def attach_intelligence(app, *, guard_fn, query_fn, exec_fn, status_fn):
    """Mevcut Flask uygulamasına ek zekâ uçlarını (intelligence, graph, agents, report, visual-audit) bağlar."""
    if "malt_ai_ext" in app.blueprints:
        return

    from .agents import AGENT_ROLES, AgentManager
    from .knowledge_graph import KG_SCHEMA, KnowledgeGraphStore
    from .recovery import RECOVERY_SCHEMA, read_analytics_snapshot
    from .report_engine import (
        REPORT_TEMPLATES,
        render_csv_bom,
        render_html_report,
        render_json_report,
        render_markdown_report,
    )
    from .router import HybridModelRouter
    from .visual_audit import audit_game_cards

    ext_bp.kg_schema = KG_SCHEMA
    ext_bp.recovery_schema = RECOVERY_SCHEMA

    kg = KnowledgeGraphStore(exec_fn, query_fn)
    router = HybridModelRouter(status_fn)
    agent_manager = AgentManager()

    @ext_bp.route("/api/assistant/intelligence")
    def api_intelligence():
        g = guard_fn()
        if g:
            return g
        task = (request.args.get("task") or "chat").strip()
        return jsonify(
            route=router.route(task).__dict__,
            analytics=read_analytics_snapshot(query_fn),
            workflows_engine="webhook_backed_only",
        )

    @ext_bp.route("/api/assistant/graph")
    def api_graph():
        g = guard_fn()
        if g:
            return g
        node_type = (request.args.get("type") or "host").strip()
        node_id = (request.args.get("id") or "").strip()
        edges = kg.neighbors(node_type, node_id) if node_id else []
        return jsonify(nodes=edges)

    @ext_bp.route("/api/assistant/agents", methods=["GET", "POST"])
    def api_agents():
        g = guard_fn()
        if g:
            return g
        payload = request.get_json(silent=True) or {} if request.method == "POST" else {}
        prompt = str(payload.get("prompt") or request.args.get("prompt") or "").strip()[:2000]
        tasks = [t.__dict__ for t in agent_manager.plan(prompt)]
        return jsonify(
            roles=AGENT_ROLES,
            prompt=prompt,
            tasks=tasks,
            execution_mode="preview_only",
        )

    @ext_bp.route("/api/assistant/report/preview", methods=["POST"])
    def api_report_preview():
        g = guard_fn()
        if g:
            return g
        payload = request.get_json(silent=True) or {}
        title = str(payload.get("title") or "Malt AI Rapor Önizleme").strip()[:160]
        template = str(payload.get("template") or "Executive Report").strip()
        fmt = str(payload.get("format") or "html").strip().lower()
        theme = "light" if str(payload.get("theme") or "dark").strip().lower() == "light" else "dark"
        agent = str(payload.get("agent") or "Reporting Agent").strip()[:80]
        raw_sections = payload.get("sections") or []
        sections = [
            {
                "heading": str(s.get("heading") or "Bölüm")[:120],
                "body": str(s.get("body") or "")[:12000],
            }
            for s in raw_sections[:30]
            if isinstance(s, dict)
        ]
        if not sections:
            sections = [{"heading": "Özet", "body": "Önizleme için bölüm verisi sağlanmadı."}]

        if fmt == "md":
            content = render_markdown_report(title, template, sections, agent=agent)
            return jsonify(
                format="md",
                template=template,
                templates=list(REPORT_TEMPLATES),
                preview_mode="inline",
                content=content,
            )
        if fmt == "html":
            content = render_html_report(title, template, sections, theme=theme)
            return jsonify(
                format="html",
                template=template,
                theme=theme,
                templates=list(REPORT_TEMPLATES),
                preview_mode="inline",
                content=content,
            )
        if fmt == "json":
            content = render_json_report(title, template, {"agent": agent, "sections": sections})
            return jsonify(
                format="json",
                template=template,
                templates=list(REPORT_TEMPLATES),
                preview_mode="inline",
                content=content,
            )
        if fmt == "csv":
            rows = payload.get("rows") if isinstance(payload.get("rows"), list) else sections
            clean_rows = [r for r in rows[:200] if isinstance(r, dict)]
            csv_bytes = render_csv_bom(clean_rows)
            return jsonify(
                format="csv",
                template=template,
                templates=list(REPORT_TEMPLATES),
                preview_mode="base64_utf8_bom",
                encoding="utf-8-sig",
                content_b64=base64.b64encode(csv_bytes).decode("ascii"),
            )
        return jsonify(
            error="Desteklenmeyen rapor formatı (md, html, json, csv).",
            supported_formats=["md", "html", "json", "csv"],
        ), 400

    @ext_bp.route("/api/assistant/visual-audit/preview", methods=["POST"])
    def api_visual_audit_preview():
        g = guard_fn()
        if g:
            return g
        payload = request.get_json(silent=True) or {}
        raw_cards = payload.get("cards") or []
        cards = [c for c in raw_cards[:200] if isinstance(c, dict)]
        findings = [f.__dict__ for f in audit_game_cards(cards)]
        return jsonify(
            target_url=str(payload.get("target_url") or "").strip()[:300],
            checked_cards=len(cards),
            findings_count=len(findings),
            findings=findings,
            verification_required=True,
            execution_mode="preview_only",
        )

    app.register_blueprint(ext_bp)
