# -*- coding: utf-8 -*-
"""Malt AI modüler genişletme paketi için geriye dönük uyumlu Flask köprüsü."""

from flask import Blueprint, jsonify, request

ext_bp = Blueprint("malt_ai_ext", __name__)


def attach_intelligence(app, *, guard_fn, query_fn, exec_fn, status_fn):
    """Mevcut Flask uygulamasına ek zekâ uçlarını (intelligence, graph, agents) bağlar."""
    if "malt_ai_ext" in app.blueprints:
        return

    from .agents import AGENT_ROLES, AgentManager
    from .knowledge_graph import KG_SCHEMA, KnowledgeGraphStore
    from .recovery import RECOVERY_SCHEMA, read_analytics_snapshot
    from .router import HybridModelRouter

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

    app.register_blueprint(ext_bp)
