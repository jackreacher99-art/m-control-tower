import time
from typing import Any, Callable, Dict, List


KG_SCHEMA = """
CREATE TABLE IF NOT EXISTS kg_edges(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    src_type TEXT NOT NULL,
    src_id TEXT NOT NULL,
    relation TEXT NOT NULL,
    dst_type TEXT NOT NULL,
    dst_id TEXT NOT NULL,
    ts REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_kg_src ON kg_edges(src_type, src_id);
CREATE INDEX IF NOT EXISTS idx_kg_dst ON kg_edges(dst_type, dst_id);
"""


class KnowledgeGraphStore:
    def __init__(self, exec_fn: Callable, query_fn: Callable):
        self._exec = exec_fn
        self._query = query_fn

    def link(self, src_type: str, src_id: str, relation: str, dst_type: str, dst_id: str) -> None:
        self._exec(
            "INSERT INTO kg_edges(src_type,src_id,relation,dst_type,dst_id,ts) VALUES(?,?,?,?,?,?)",
            (src_type, src_id, relation, dst_type, dst_id, time.time()),
        )

    def neighbors(self, node_type: str, node_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        rows = self._query(
            """SELECT src_type,src_id,relation,dst_type,dst_id,ts FROM kg_edges
               WHERE (src_type=? AND src_id=?) OR (dst_type=? AND dst_id=?)
               ORDER BY id DESC LIMIT ?""",
            (node_type, node_id, node_type, node_id, max(1, min(200, int(limit)))),
        )
        return [
            {"src": f"{r[0]}:{r[1]}", "relation": r[2], "dst": f"{r[3]}:{r[4]}", "ts": r[5]}
            for r in rows
        ]
