import importlib
import pytest


def test_blueprint_and_core_routes_preserved(monkeypatch, tmp_path):
    monkeypatch.setenv("MALT_AI_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MALT_AI_ALLOW_ANON", "1")
    flask = pytest.importorskip("flask")
    app = flask.Flask(__name__)

    mod = importlib.import_module("malt_assistant")
    mod.register_assistant(app, after_request_widget=False)

    rules = {r.rule for r in app.url_map.iter_rules()}
    for required in (
        "/assistant",
        "/assistant/widget.js",
        "/api/assistant/status",
        "/api/assistant/chat",
        "/api/assistant/memory",
        "/api/assistant/webhook",
        "/api/assistant/alerts",
        "/api/assistant/activity",
        "/api/assistant/reports",
    ):
        assert required in rules


def test_webhook_dedup_and_status(monkeypatch, tmp_path):
    monkeypatch.setenv("MALT_AI_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MALT_AI_ALLOW_ANON", "1")
    flask = pytest.importorskip("flask")
    app = flask.Flask(__name__)
    mod = importlib.import_module("malt_assistant")
    mod.register_assistant(app, after_request_widget=False)

    client = app.test_client()
    payload = {"source": "cw", "level": "error", "url": "https://example.com", "message": "502"}
    r1 = client.post("/api/assistant/webhook", json=payload)
    r2 = client.post("/api/assistant/webhook", json=payload)
    assert r1.status_code == 202
    assert r2.status_code == 202 and r2.get_json().get("duplicate") is True
