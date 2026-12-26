from flask import Blueprint, jsonify, request

ext_bp = Blueprint("malt_ai_ext", __name__)


def attach_intelligence(app, *, guard_fn, query_fn, exec_fn, status_fn):
    if "malt_ai_ext" in app.blueprints:
        return
    from .knowledge_graph import KG_SCHEMA, KnowledgeGraphStore
    from .recovery import RECOVERY_SCHEMA, read_analytics_snapshot
    from .router import HybridModelRouter

    with app.app_context():
        pass
    # Mevcut db() bağlamında çağrılacak şema yardımcıları
    ext_bp.kg_schema = KG_SCHEMA
    ext_bp.recovery_schema = RECOVERY_SCHEMA
    kg = KnowledgeGraphStore(exec_fn, query_fn)
    router = HybridModelRouter(status_fn)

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

    app.register_blueprint(ext_bp)
