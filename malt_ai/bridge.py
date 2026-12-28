# -*- coding: utf-8 -*-
"""Malt AI modüler genişletme paketi için geriye dönük uyumlu Flask köprüsü."""

import base64
import os
import uuid
from flask import Blueprint, jsonify, request

ext_bp = Blueprint("malt_ai_ext", __name__)


def attach_intelligence(app, *, guard_fn, query_fn, exec_fn, status_fn):
    """Mevcut Flask uygulamasına ek zekâ, rapor, görsel denetim ve arka plan agent uçlarını bağlar."""
    if "malt_ai_ext" in app.blueprints:
        return

    from .agents import AGENT_ROLES, AgentManager
    from .background_agents import (
        BG_AGENT_ROLES,
        BG_AGENT_SCHEMA,
        BackgroundAgentQueue,
        BackgroundTaskPolicy,
    )
    from .knowledge_graph import KG_SCHEMA, KnowledgeGraphStore
    from .recovery import RECOVERY_SCHEMA, read_analytics_snapshot
    from .report_engine import (
        REPORT_TEMPLATES,
        render_csv_bom,
        render_html_report,
        render_json_report,
        render_markdown_report,
    )
    from .response_engine import RESPONSE_STYLES, build_response_payload
    from .router import HybridModelRouter
    from .visual_audit import audit_game_cards

    ext_bp.kg_schema = KG_SCHEMA
    ext_bp.recovery_schema = RECOVERY_SCHEMA
    ext_bp.bg_agent_schema = BG_AGENT_SCHEMA

    allowed_hosts = [
        h.strip()
        for h in (os.getenv("MALT_AI_SCAN_HOSTS") or "").split(",")
        if h.strip()
    ]
    kg = KnowledgeGraphStore(exec_fn, query_fn)
    router = HybridModelRouter(status_fn)
    agent_manager = AgentManager()
    bg_queue = BackgroundAgentQueue(
        exec_fn,
        query_fn,
        policy=BackgroundTaskPolicy(read_only_default=True, allowed_hosts=allowed_hosts),
    )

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
            response_styles=list(RESPONSE_STYLES),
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
            background_roles=BG_AGENT_ROLES,
            prompt=prompt,
            tasks=tasks,
            execution_mode="preview_only",
        )

    @ext_bp.route("/api/assistant/response/format", methods=["POST"])
    def api_response_format():
        g = guard_fn()
        if g:
            return g
        payload = request.get_json(silent=True) or {}
        raw_text = str(payload.get("text") or "")[:30000]
        style = payload.get("style")
        conf = payload.get("confidence")
        findings = payload.get("findings") if isinstance(payload.get("findings"), list) else None
        res = build_response_payload(raw_text, style=style, confidence=conf, findings=findings)
        return jsonify(
            style=res.style,
            styles=list(RESPONSE_STYLES),
            confidence_note=res.confidence_note,
            html_fragment=res.html_fragment,
            sections=res.sections,
        )

    @ext_bp.route("/api/assistant/bg-tasks", methods=["GET", "POST"])
    def api_bg_tasks():
        g = guard_fn()
        if g:
            return g
        if request.method == "GET":
            return jsonify(items=bg_queue.list_tasks(limit=50), roles=BG_AGENT_ROLES)
        payload = request.get_json(silent=True) or {}
        role = str(payload.get("agent_role") or "system_health").strip()
        trigger = str(payload.get("trigger_type") or "manual").strip()
        host = str(payload.get("target_host") or "").strip()
        priority = int(payload.get("priority") or 5)
        requires_approval = bool(payload.get("requires_approval"))
        task_id = f"bg_{uuid.uuid4().hex[:10]}"
        try:
            created = bg_queue.enqueue(
                task_id,
                role,
                trigger_type=trigger,
                target_host=host,
                payload=payload.get("payload") if isinstance(payload.get("payload"), dict) else {},
                priority=priority,
                requires_approval=requires_approval,
            )
        except PermissionError as exc:
            return jsonify(error=str(exc), code="host_not_allowed"), 403
        bg_queue.push_notification(
            f"ntf_{uuid.uuid4().hex[:10]}",
            task_id,
            role,
            "info",
            "Arka plan görevi kuyruğa alındı",
            f"{role} ({trigger}) kaydedildi; ayrı worker süreci tarafından işlenmeyi bekliyor.",
        )
        return jsonify(ok=True, task=created, worker_note="queue_persisted_only"), 202

    @ext_bp.route("/api/assistant/bg-tasks/<task_id>/stop", methods=["POST"])
    def api_bg_task_stop(task_id):
        g = guard_fn()
        if g:
            return g
        bg_queue.stop(task_id)
        return jsonify(ok=True, task_id=task_id, status="stopped")

    @ext_bp.route("/api/assistant/bg-notifications")
    def api_bg_notifications():
        g = guard_fn()
        if g:
            return g
        return jsonify(items=bg_queue.list_notifications(limit=30))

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
            return jsonify(format="md", template=template, templates=list(REPORT_TEMPLATES), preview_mode="inline", content=content)
        if fmt == "html":
            content = render_html_report(title, template, sections, theme=theme)
            return jsonify(format="html", template=template, theme=theme, templates=list(REPORT_TEMPLATES), preview_mode="inline", content=content)
        if fmt == "json":
            content = render_json_report(title, template, {"agent": agent, "sections": sections})
            return jsonify(format="json", template=template, templates=list(REPORT_TEMPLATES), preview_mode="inline", content=content)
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
        return jsonify(error="Desteklenmeyen rapor formatı (md, html, json, csv).", supported_formats=["md", "html", "json", "csv"]), 400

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
