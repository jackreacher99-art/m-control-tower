from typing import Any, Callable, Dict

RECOVERY_SCHEMA = """
CREATE TABLE IF NOT EXISTS job_checkpoints(
    job_id TEXT PRIMARY KEY,
    stage TEXT NOT NULL,
    last_event_id INTEGER DEFAULT 0,
    status TEXT NOT NULL,
    updated_ts REAL NOT NULL
);
"""


def read_analytics_snapshot(query_fn: Callable) -> Dict[str, Any]:
    done = query_fn("SELECT COUNT(*) FROM job WHERE status='done'", one=True)[0]
    failed = query_fn("SELECT COUNT(*) FROM job WHERE status='error'", one=True)[0]
    scans = query_fn("SELECT COUNT(*) FROM scan_log", one=True)[0]
    open_alerts = query_fn("SELECT COUNT(*) FROM alerts WHERE status='open'", one=True)[0]
    return {
        "completed_jobs": done,
        "failed_jobs": failed,
        "total_scans": scans,
        "open_alerts": open_alerts,
        "estimated_cost_usd": "ölçülmedi",
    }
