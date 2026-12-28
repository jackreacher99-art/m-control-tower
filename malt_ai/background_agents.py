# -*- coding: utf-8 -*-
"""Malt AI Background Agent Orchestrator - Kalıcı görev kuyruğu ve koordinasyon."""

import json
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

BG_AGENT_ROLES: Dict[str, str] = {
    "research_intelligence": "Research Intelligence Agent",
    "website_monitoring": "Website Monitoring Agent",
    "visual_intelligence": "Visual Intelligence Agent",
    "security_intelligence": "Security Intelligence Agent",
    "system_health": "System Health Agent",
    "data_intelligence": "Data Intelligence Agent",
    "verification": "Verification Agent",
    "reporting": "Reporting Agent",
    "memory_knowledge": "Memory & Knowledge Agent",
    "performance_optimization": "Performance Optimization Agent",
}

TRIGGER_TYPES = ("schedule", "event", "threshold", "manual", "dependency")
TASK_STATES = ("queued", "planning", "running", "verification", "needs_approval", "completed", "failed", "stopped")

BG_AGENT_SCHEMA = """
CREATE TABLE IF NOT EXISTS bg_agent_tasks(
    id TEXT PRIMARY KEY,
    agent_role TEXT NOT NULL,
    trigger_type TEXT NOT NULL,
    target_host TEXT DEFAULT '',
    payload_json TEXT NOT NULL,
    status TEXT NOT NULL,
    priority INTEGER DEFAULT 5,
    attempts INTEGER DEFAULT 0,
    max_attempts INTEGER DEFAULT 3,
    requires_approval INTEGER DEFAULT 0,
    last_error TEXT DEFAULT '',
    result_json TEXT DEFAULT '{}',
    created_ts REAL NOT NULL,
    updated_ts REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_bg_tasks_status ON bg_agent_tasks(status, priority, created_ts);

CREATE TABLE IF NOT EXISTS bg_agent_notifications(
    id TEXT PRIMARY KEY,
    task_id TEXT DEFAULT '',
    agent_role TEXT NOT NULL,
    level TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    read_flag INTEGER DEFAULT 0,
    created_ts REAL NOT NULL
);
"""


@dataclass
class BackgroundTaskPolicy:
    read_only_default: bool = True
    allowed_hosts: List[str] = None
    max_concurrent: int = 2

    def is_host_allowed(self, host: str) -> bool:
        h = (host or "").strip().lower().removeprefix("www.")
        if not h:
            return True
        allowed = [
            (x or "").strip().lower().removeprefix("www.")
            for x in (self.allowed_hosts or [])
            if (x or "").strip()
        ]
        if not allowed:
            return False
        return any(h == a or h.endswith("." + a) for a in allowed)


class BackgroundAgentQueue:
    def __init__(self, exec_fn: Callable, query_fn: Callable, policy: Optional[BackgroundTaskPolicy] = None):
        self.exec_fn = exec_fn
        self.query_fn = query_fn
        self.policy = policy or BackgroundTaskPolicy(allowed_hosts=[])

    def ensure_schema(self) -> None:
        for stmt in (s.strip() for s in BG_AGENT_SCHEMA.split(";") if s.strip()):
            self.exec_fn(stmt + ";")

    def enqueue(
        self,
        task_id: str,
        agent_role: str,
        *,
        trigger_type: str = "manual",
        target_host: str = "",
        payload: Optional[Dict[str, Any]] = None,
        priority: int = 5,
        max_attempts: int = 3,
        requires_approval: bool = False,
    ) -> Dict[str, Any]:
        role = agent_role if agent_role in BG_AGENT_ROLES else "system_health"
        trig = trigger_type if trigger_type in TRIGGER_TYPES else "manual"
        host = (target_host or "").strip().lower().removeprefix("www.")
        if host and not self.policy.is_host_allowed(host):
            raise PermissionError(f"Hedef alan adı izin listesinde değil: {host}")

        now = time.time()
        status = "needs_approval" if requires_approval else "queued"
        self.exec_fn(
            """
            INSERT INTO bg_agent_tasks(
                id, agent_role, trigger_type, target_host, payload_json, status,
                priority, attempts, max_attempts, requires_approval, created_ts, updated_ts
            ) VALUES(?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?)
            """,
            (
                task_id,
                role,
                trig,
                host,
                json.dumps(payload or {}, ensure_ascii=False),
                status,
                max(1, min(10, int(priority))),
                max(1, min(5, int(max_attempts))),
                1 if requires_approval else 0,
                now,
                now,
            ),
        )
        return {"id": task_id, "agent_role": role, "trigger_type": trig, "target_host": host, "status": status}

    def transition(
        self,
        task_id: str,
        status: str,
        *,
        error: str = "",
        result: Optional[Dict[str, Any]] = None,
        increment_attempt: bool = False,
    ) -> None:
        st = status if status in TASK_STATES else "failed"
        now = time.time()
        if increment_attempt:
            self.exec_fn(
                """
                UPDATE bg_agent_tasks
                SET status=?, attempts=attempts+1, last_error=?, result_json=?, updated_ts=?
                WHERE id=?
                """,
                (st, error[:500], json.dumps(result or {}, ensure_ascii=False), now, task_id),
            )
        else:
            self.exec_fn(
                """
                UPDATE bg_agent_tasks
                SET status=?, last_error=?, result_json=?, updated_ts=?
                WHERE id=?
                """,
                (st, error[:500], json.dumps(result or {}, ensure_ascii=False), now, task_id),
            )

    def stop(self, task_id: str) -> None:
        self.transition(task_id, "stopped", error="Kullanıcı tarafından durduruldu.")

    def list_tasks(self, limit: int = 50) -> List[Dict[str, Any]]:
        rows = self.query_fn(
            """
            SELECT id, agent_role, trigger_type, target_host, status, priority,
                   attempts, max_attempts, requires_approval, last_error, created_ts, updated_ts
            FROM bg_agent_tasks
            ORDER BY updated_ts DESC
            LIMIT ?
            """,
            (max(1, min(200, int(limit))),),
        )
        return [
            {
                "id": r[0],
                "agent_role": r[1],
                "agent_name": BG_AGENT_ROLES.get(r[1], r[1]),
                "trigger_type": r[2],
                "target_host": r[3],
                "status": r[4],
                "priority": r[5],
                "attempts": r[6],
                "max_attempts": r[7],
                "requires_approval": bool(r[8]),
                "last_error": r[9],
                "created_ts": r[10],
                "updated_ts": r[11],
            }
            for r in rows
        ]

    def push_notification(self, notif_id: str, task_id: str, agent_role: str, level: str, title: str, body: str) -> None:
        self.exec_fn(
            """
            INSERT INTO bg_agent_notifications(id, task_id, agent_role, level, title, body, read_flag, created_ts)
            VALUES(?, ?, ?, ?, ?, ?, 0, ?)
            """,
            (notif_id, task_id, agent_role, level[:20], title[:160], body[:1000], time.time()),
        )

    def list_notifications(self, limit: int = 30) -> List[Dict[str, Any]]:
        rows = self.query_fn(
            """
            SELECT id, task_id, agent_role, level, title, body, read_flag, created_ts
            FROM bg_agent_notifications
            ORDER BY created_ts DESC
            LIMIT ?
            """,
            (max(1, min(100, int(limit))),),
        )
        return [
            {
                "id": r[0],
                "task_id": r[1],
                "agent_role": r[2],
                "level": r[3],
                "title": r[4],
                "body": r[5],
                "read": bool(r[6]),
                "created_ts": r[7],
            }
            for r in rows
        ]
