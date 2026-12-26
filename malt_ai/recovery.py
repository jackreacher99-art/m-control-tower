# -*- coding: utf-8 -*-
"""Malt AI görev kurtarma (checkpoint) ve analitik anlık görüntü yardımcıları."""

import time
from typing import Any, Callable, Dict, Optional

RECOVERY_SCHEMA = """
CREATE TABLE IF NOT EXISTS job_checkpoints(
    job_id TEXT PRIMARY KEY,
    stage TEXT NOT NULL,
    last_event_id INTEGER DEFAULT 0,
    status TEXT NOT NULL,
    updated_ts REAL NOT NULL
);
"""


def save_checkpoint(
    exec_fn: Callable,
    job_id: str,
    stage: str,
    status: str,
    last_event_id: int = 0,
    *,
    updated_ts: Optional[float] = None,
) -> None:
    """Görev aşamasını idempotent biçimde job_checkpoints tablosuna kaydeder veya günceller."""
    jid = str(job_id or "").strip()
    if not jid:
        raise ValueError("job_id boş olamaz.")
    stg = str(stage or "init").strip()[:120]
    st = str(status or "running").strip()[:40]
    ev_id = max(0, int(last_event_id or 0))
    ts = float(time.time() if updated_ts is None else updated_ts)

    exec_fn(
        """
        INSERT INTO job_checkpoints(job_id, stage, last_event_id, status, updated_ts)
        VALUES(?, ?, ?, ?, ?)
        ON CONFLICT(job_id) DO UPDATE SET
            stage = excluded.stage,
            last_event_id = CASE
                WHEN excluded.last_event_id >= job_checkpoints.last_event_id
                THEN excluded.last_event_id
                ELSE job_checkpoints.last_event_id
            END,
            status = excluded.status,
            updated_ts = excluded.updated_ts
        """,
        (jid, stg, ev_id, st, ts),
    )


def get_checkpoint(query_fn: Callable, job_id: str) -> Optional[Dict[str, Any]]:
    """Belirtilen görev için son checkpoint kaydını sözlük olarak döndürür."""
    jid = str(job_id or "").strip()
    if not jid:
        return None
    row = query_fn(
        """
        SELECT job_id, stage, last_event_id, status, updated_ts
        FROM job_checkpoints
        WHERE job_id = ?
        """,
        (jid,),
        one=True,
    )
    if not row:
        return None
    return {
        "job_id": row[0],
        "stage": row[1],
        "last_event_id": int(row[2] or 0),
        "status": row[3],
        "updated_ts": float(row[4] or 0.0),
    }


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
