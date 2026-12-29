from __future__ import annotations

import json
import sqlite3
import sys
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator


def _resolve_schema_path() -> Path:
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            bundled = Path(meipass) / "app" / "db" / "schema.sql"
            if bundled.exists():
                return bundled
    return Path(__file__).resolve().parent / "schema.sql"


SCHEMA_PATH = _resolve_schema_path()


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class AtlasRepository:
    """Thread-safe SQLite repository for CodeAtlas repos, nodes, edges, and AI cache."""

    def __init__(
        self,
        db_path: Path | str,
        *,
        init_schema_if_missing_only: bool = False,
    ) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema(if_missing_only=init_schema_if_missing_only)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 30000;")
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA synchronous = NORMAL;")
        return conn

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            conn = self._connect()
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def _init_schema(self, *, if_missing_only: bool = False) -> None:
        if if_missing_only and self.db_path.exists():
            with self.connection() as conn:
                existing = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'repos' LIMIT 1"
                ).fetchone()
                if existing is not None:
                    return
        ddl = SCHEMA_PATH.read_text(encoding="utf-8")
        with self.connection() as conn:
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.executescript(ddl)

    # ------------------------------------------------------------------
    # Repositories
    # ------------------------------------------------------------------
    def upsert_repo(
        self,
        repo_id: str,
        name: str,
        root_path: str,
        status: str = "indexing",
    ) -> dict[str, Any]:
        now = utc_now_iso()
        with self.connection() as conn:
            existing = conn.execute(
                "SELECT id FROM repos WHERE root_path = ?",
                (root_path,),
            ).fetchone()
            if existing:
                actual_id = existing["id"]
                conn.execute(
                    """
                    UPDATE repos
                    SET name = ?, status = ?, error_message = NULL
                    WHERE id = ?
                    """,
                    (name, status, actual_id),
                )
                repo_id = actual_id
            else:
                conn.execute(
                    """
                    INSERT INTO repos (id, name, root_path, status, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (repo_id, name, root_path, status, now),
                )
            row = conn.execute("SELECT * FROM repos WHERE id = ?", (repo_id,)).fetchone()
            return self._row_to_repo(conn, row)

    def update_repo_status(
        self,
        repo_id: str,
        status: str,
        *,
        error_message: str | None = None,
        file_count: int | None = None,
        node_count: int | None = None,
        edge_count: int | None = None,
        languages: dict[str, int] | None = None,
        parse_duration_ms: int | None = None,
        indexed_at: str | None = None,
    ) -> None:
        fields: list[str] = ["status = ?"]
        values: list[Any] = [status]
        if error_message is not None or status != "failed":
            fields.append("error_message = ?")
            values.append(error_message)
        if file_count is not None:
            fields.append("file_count = ?")
            values.append(file_count)
        if node_count is not None:
            fields.append("node_count = ?")
            values.append(node_count)
        if edge_count is not None:
            fields.append("edge_count = ?")
            values.append(edge_count)
        if languages is not None:
            fields.append("languages_json = ?")
            values.append(json.dumps(languages, ensure_ascii=False))
        if parse_duration_ms is not None:
            fields.append("parse_duration_ms = ?")
            values.append(parse_duration_ms)
        if indexed_at is not None:
            fields.append("indexed_at = ?")
            values.append(indexed_at)

        values.append(repo_id)
        with self.connection() as conn:
            conn.execute(
                f"UPDATE repos SET {', '.join(fields)} WHERE id = ?",
                values,
            )

    def get_repo(self, repo_id: str) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM repos WHERE id = ?", (repo_id,)).fetchone()
            return self._row_to_repo(conn, row) if row else None

    def get_repo_by_root(self, root_path: str) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM repos WHERE root_path = ?", (root_path,)).fetchone()
            return self._row_to_repo(conn, row) if row else None

    def list_repos(self) -> list[dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM repos ORDER BY COALESCE(indexed_at, created_at) DESC"
            ).fetchall()
            return [self._row_to_repo(conn, r) for r in rows]

    def delete_repo(self, repo_id: str) -> bool:
        with self.connection() as conn:
            conn.execute("DELETE FROM ai_cache WHERE repo_id = ?", (repo_id,))
            cur = conn.execute("DELETE FROM repos WHERE id = ?", (repo_id,))
            return cur.rowcount > 0

    def _row_to_repo(self, conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
        repo_id = row["id"]
        level_rows = conn.execute(
            "SELECT level, COUNT(*) AS cnt FROM nodes WHERE repo_id = ? GROUP BY level",
            (repo_id,),
        ).fetchall()
        level_counts = {r["level"]: r["cnt"] for r in level_rows}

        conf_rows = conn.execute(
            "SELECT confidence, COUNT(*) AS cnt FROM edges WHERE repo_id = ? GROUP BY confidence",
            (repo_id,),
        ).fetchall()
        confidence_counts = {r["confidence"]: r["cnt"] for r in conf_rows}

        return {
            "id": repo_id,
            "name": row["name"],
            "root_path": row["root_path"],
            "status": row["status"],
            "error_message": row["error_message"],
            "file_count": row["file_count"],
            "node_count": row["node_count"],
            "edge_count": row["edge_count"],
            "l1_count": level_counts.get("L1_MODULE", 0),
            "l2_count": level_counts.get("L2_FILE", 0),
            "l3_count": level_counts.get("L3_SYMBOL", 0),
            "languages": json.loads(row["languages_json"] or "{}"),
            "confidence_counts": {
                "exact": confidence_counts.get("exact", 0),
                "inferred": confidence_counts.get("inferred", 0),
                "heuristic": confidence_counts.get("heuristic", 0),
            },
            "parse_duration_ms": row["parse_duration_ms"],
            "indexed_at": row["indexed_at"],
            "created_at": row["created_at"],
        }

    # ------------------------------------------------------------------
    # Graph Bulk Replacement & Queries
    # ------------------------------------------------------------------
    def replace_repo_graph(
        self,
        repo_id: str,
        nodes: Iterable[dict[str, Any]],
        edges: Iterable[dict[str, Any]],
    ) -> tuple[int, int]:
        node_tuples = [
            (
                n["id"],
                repo_id,
                n["level"],
                n["kind"],
                n["name"],
                n["qualified_name"],
                n.get("parent_id"),
                n.get("file_path"),
                n.get("language"),
                n.get("start_line"),
                n.get("end_line"),
                int(n.get("loc", 0) or 0),
                1 if n.get("is_test") else 0,
                json.dumps(n.get("metadata", {}), ensure_ascii=False),
            )
            for n in nodes
        ]
        edge_tuples = [
            (
                e["id"],
                repo_id,
                e["level"],
                e["source_id"],
                e["target_id"],
                e["kind"],
                e.get("confidence", "exact"),
                int(e.get("weight", 1) or 1),
                e.get("evidence_file"),
                e.get("evidence_line"),
            )
            for e in edges
        ]

        with self.connection() as conn:
            conn.execute("DELETE FROM edges WHERE repo_id = ?", (repo_id,))
            conn.execute("DELETE FROM nodes WHERE repo_id = ?", (repo_id,))
            conn.executemany(
                """
                INSERT OR REPLACE INTO nodes (
                    id, repo_id, level, kind, name, qualified_name, parent_id,
                    file_path, language, start_line, end_line, loc, is_test, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                node_tuples,
            )
            conn.executemany(
                """
                INSERT OR REPLACE INTO edges (
                    id, repo_id, level, source_id, target_id, kind, confidence,
                    weight, evidence_file, evidence_line
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                edge_tuples,
            )
        return len(node_tuples), len(edge_tuples)

    @staticmethod
    def _row_to_node(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "repo_id": row["repo_id"],
            "level": row["level"],
            "kind": row["kind"],
            "name": row["name"],
            "qualified_name": row["qualified_name"],
            "parent_id": row["parent_id"],
            "file_path": row["file_path"],
            "language": row["language"],
            "start_line": row["start_line"],
            "end_line": row["end_line"],
            "loc": row["loc"],
            "is_test": bool(row["is_test"]),
            "metadata": json.loads(row["metadata_json"] or "{}"),
        }

    @staticmethod
    def _row_to_edge(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "repo_id": row["repo_id"],
            "level": row["level"],
            "source_id": row["source_id"],
            "target_id": row["target_id"],
            "kind": row["kind"],
            "confidence": row["confidence"],
            "weight": row["weight"],
            "evidence_file": row["evidence_file"],
            "evidence_line": row["evidence_line"],
        }

    def get_node(self, repo_id: str, node_id: str) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM nodes WHERE repo_id = ? AND id = ?",
                (repo_id, node_id),
            ).fetchone()
            return self._row_to_node(row) if row else None

    def get_nodes_by_ids(self, repo_id: str, node_ids: Iterable[str]) -> list[dict[str, Any]]:
        ids = list(dict.fromkeys(node_ids))
        if not ids:
            return []
        result: list[dict[str, Any]] = []
        with self.connection() as conn:
            # SQLite max variable limit safety: chunk by 400
            for i in range(0, len(ids), 400):
                chunk = ids[i : i + 400]
                placeholders = ",".join("?" for _ in chunk)
                rows = conn.execute(
                    f"SELECT * FROM nodes WHERE repo_id = ? AND id IN ({placeholders})",
                    [repo_id, *chunk],
                ).fetchall()
                result.extend(self._row_to_node(r) for r in rows)
        return result

    def get_nodes_by_level(self, repo_id: str, level: str) -> list[dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM nodes WHERE repo_id = ? AND level = ? ORDER BY name ASC",
                (repo_id, level),
            ).fetchall()
            return [self._row_to_node(r) for r in rows]

    def get_child_nodes(
        self,
        repo_id: str,
        parent_id: str,
        level: str | None = None,
    ) -> list[dict[str, Any]]:
        with self.connection() as conn:
            if level:
                rows = conn.execute(
                    "SELECT * FROM nodes WHERE repo_id = ? AND parent_id = ? AND level = ? ORDER BY start_line ASC, name ASC",
                    (repo_id, parent_id, level),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM nodes WHERE repo_id = ? AND parent_id = ? ORDER BY start_line ASC, name ASC",
                    (repo_id, parent_id),
                ).fetchall()
            return [self._row_to_node(r) for r in rows]

    def get_nodes_by_file(self, repo_id: str, file_path: str) -> list[dict[str, Any]]:
        normalized = file_path.replace("\\", "/")
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM nodes WHERE repo_id = ? AND file_path = ? ORDER BY start_line ASC, level ASC",
                (repo_id, normalized),
            ).fetchall()
            return [self._row_to_node(r) for r in rows]

    def get_all_nodes(self, repo_id: str) -> list[dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM nodes WHERE repo_id = ?",
                (repo_id,),
            ).fetchall()
            return [self._row_to_node(r) for r in rows]

    def get_edges_by_level(
        self,
        repo_id: str,
        level: str,
        include_heuristic: bool = False,
    ) -> list[dict[str, Any]]:
        with self.connection() as conn:
            if include_heuristic:
                rows = conn.execute(
                    "SELECT * FROM edges WHERE repo_id = ? AND level = ?",
                    (repo_id, level),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM edges WHERE repo_id = ? AND level = ? AND confidence != 'heuristic'",
                    (repo_id, level),
                ).fetchall()
            return [self._row_to_edge(r) for r in rows]

    def get_all_edges(
        self,
        repo_id: str,
        include_heuristic: bool = True,
    ) -> list[dict[str, Any]]:
        with self.connection() as conn:
            if include_heuristic:
                rows = conn.execute(
                    "SELECT * FROM edges WHERE repo_id = ?",
                    (repo_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM edges WHERE repo_id = ? AND confidence != 'heuristic'",
                    (repo_id,),
                ).fetchall()
            return [self._row_to_edge(r) for r in rows]

    def get_edges_for_node(
        self,
        repo_id: str,
        node_id: str,
        include_heuristic: bool = False,
    ) -> list[dict[str, Any]]:
        with self.connection() as conn:
            if include_heuristic:
                rows = conn.execute(
                    "SELECT * FROM edges WHERE repo_id = ? AND (source_id = ? OR target_id = ?)",
                    (repo_id, node_id, node_id),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM edges
                    WHERE repo_id = ?
                      AND (source_id = ? OR target_id = ?)
                      AND confidence != 'heuristic'
                    """,
                    (repo_id, node_id, node_id),
                ).fetchall()
            return [self._row_to_edge(r) for r in rows]

    def get_edges_by_evidence_file(
        self,
        repo_id: str,
        file_path: str,
        include_heuristic: bool = False,
    ) -> list[dict[str, Any]]:
        normalized = file_path.replace("\\", "/")
        with self.connection() as conn:
            if include_heuristic:
                rows = conn.execute(
                    "SELECT * FROM edges WHERE repo_id = ? AND evidence_file = ? ORDER BY evidence_line ASC",
                    (repo_id, normalized),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM edges
                    WHERE repo_id = ? AND evidence_file = ? AND confidence != 'heuristic'
                    ORDER BY evidence_line ASC
                    """,
                    (repo_id, normalized),
                ).fetchall()
            return [self._row_to_edge(r) for r in rows]

    def search_nodes(
        self,
        repo_id: str,
        query: str,
        limit: int = 30,
    ) -> list[dict[str, Any]]:
        q = query.strip()
        if not q:
            with self.connection() as conn:
                rows = conn.execute(
                    """
                    SELECT * FROM nodes
                    WHERE repo_id = ?
                    ORDER BY CASE level WHEN 'L1_MODULE' THEN 1 WHEN 'L2_FILE' THEN 2 ELSE 3 END, name ASC
                    LIMIT ?
                    """,
                    (repo_id, limit),
                ).fetchall()
                return [self._row_to_node(r) for r in rows]

        like = f"%{q}%"
        prefix = f"{q}%"
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM nodes
                WHERE repo_id = ?
                  AND (name LIKE ? COLLATE NOCASE
                       OR qualified_name LIKE ? COLLATE NOCASE
                       OR COALESCE(file_path, '') LIKE ? COLLATE NOCASE)
                ORDER BY
                  CASE
                    WHEN LOWER(name) = LOWER(?) THEN 0
                    WHEN LOWER(name) LIKE LOWER(?) THEN 1
                    WHEN LOWER(qualified_name) LIKE LOWER(?) THEN 2
                    ELSE 3
                  END,
                  CASE level WHEN 'L1_MODULE' THEN 1 WHEN 'L3_SYMBOL' THEN 2 ELSE 3 END,
                  LENGTH(name) ASC
                LIMIT ?
                """,
                (repo_id, like, like, like, q, prefix, like, limit),
            ).fetchall()
            return [self._row_to_node(r) for r in rows]

    # ------------------------------------------------------------------
    # AI Cache
    # ------------------------------------------------------------------
    def get_ai_cache(self, cache_key: str) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute(
                "SELECT payload_json, created_at FROM ai_cache WHERE cache_key = ?",
                (cache_key,),
            ).fetchone()
            if not row:
                return None
            return json.loads(row["payload_json"])

    def set_ai_cache(
        self,
        cache_key: str,
        repo_id: str,
        node_id: str,
        payload: dict[str, Any],
    ) -> None:
        with self.connection() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO ai_cache (cache_key, repo_id, node_id, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    cache_key,
                    repo_id,
                    node_id,
                    json.dumps(payload, ensure_ascii=False),
                    utc_now_iso(),
                ),
            )

    def clear_ai_cache(self, repo_id: str | None = None) -> int:
        with self.connection() as conn:
            if repo_id:
                cur = conn.execute("DELETE FROM ai_cache WHERE repo_id = ?", (repo_id,))
            else:
                cur = conn.execute("DELETE FROM ai_cache")
            return cur.rowcount

    def count_ai_cache(self) -> int:
        with self.connection() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM ai_cache").fetchone()
            return int(row["cnt"]) if row else 0

    # ------------------------------------------------------------------
    # App Settings (V0.2)
    # ------------------------------------------------------------------
    def get_setting(self, key: str) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute(
                "SELECT value_json FROM app_settings WHERE key = ?",
                (key,),
            ).fetchone()
            if not row:
                return None
            return json.loads(row["value_json"])

    def set_setting(self, key: str, value: dict[str, Any]) -> None:
        with self.connection() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO app_settings (key, value_json, updated_at)
                VALUES (?, ?, ?)
                """,
                (key, json.dumps(value, ensure_ascii=False), utc_now_iso()),
            )

    # ------------------------------------------------------------------
    # Guided Tours (V0.2)
    # ------------------------------------------------------------------
    def replace_tours(self, repo_id: str, tours: list[dict[str, Any]]) -> None:
        now = utc_now_iso()
        with self.connection() as conn:
            conn.execute("DELETE FROM tours WHERE repo_id = ?", (repo_id,))
            conn.executemany(
                """
                INSERT INTO tours (id, repo_id, title, description, source, steps_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        t["id"],
                        repo_id,
                        t["title"],
                        t["description"],
                        t.get("source", "auto"),
                        json.dumps(t.get("steps", []), ensure_ascii=False),
                        now,
                    )
                    for t in tours
                ],
            )

    def list_tours(self, repo_id: str) -> list[dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM tours WHERE repo_id = ? ORDER BY rowid ASC",
                (repo_id,),
            ).fetchall()
            return [
                {
                    "id": r["id"],
                    "repo_id": r["repo_id"],
                    "title": r["title"],
                    "description": r["description"],
                    "source": r["source"],
                    "steps": json.loads(r["steps_json"] or "[]"),
                    "created_at": r["created_at"],
                }
                for r in rows
            ]

    # ------------------------------------------------------------------
    # Architecture X-Ray Audit Findings (V0.2)
    # ------------------------------------------------------------------
    def replace_audit_findings(self, repo_id: str, findings: list[dict[str, Any]]) -> None:
        now = utc_now_iso()
        with self.connection() as conn:
            conn.execute("DELETE FROM audit_findings WHERE repo_id = ?", (repo_id,))
            conn.executemany(
                """
                INSERT INTO audit_findings (
                    id, repo_id, category, severity, title, summary,
                    node_ids_json, evidence_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        f["id"],
                        repo_id,
                        f["category"],
                        f["severity"],
                        f["title"],
                        f["summary"],
                        json.dumps(f.get("node_ids", []), ensure_ascii=False),
                        json.dumps(f.get("evidence", []), ensure_ascii=False),
                        now,
                    )
                    for f in findings
                ],
            )

    def list_audit_findings(self, repo_id: str) -> list[dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM audit_findings
                WHERE repo_id = ?
                ORDER BY CASE severity WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, rowid ASC
                """,
                (repo_id,),
            ).fetchall()
            return [
                {
                    "id": r["id"],
                    "repo_id": r["repo_id"],
                    "category": r["category"],
                    "severity": r["severity"],
                    "title": r["title"],
                    "summary": r["summary"],
                    "node_ids": json.loads(r["node_ids_json"] or "[]"),
                    "evidence": json.loads(r["evidence_json"] or "[]"),
                    "created_at": r["created_at"],
                }
                for r in rows
            ]

    # ------------------------------------------------------------------
    # File Hashes for Incremental Sync & Watch Mode (V1.0)
    # ------------------------------------------------------------------
    def replace_file_hashes(self, repo_id: str, entries: list[tuple[str, str, int]]) -> None:
        now = utc_now_iso()
        with self.connection() as conn:
            conn.execute("DELETE FROM file_hashes WHERE repo_id = ?", (repo_id,))
            conn.executemany(
                """
                INSERT INTO file_hashes (repo_id, file_path, sha256, mtime_ns, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                [(repo_id, fp, sha, mtime, now) for fp, sha, mtime in entries],
            )

    def get_file_hashes(self, repo_id: str) -> dict[str, tuple[str, int]]:
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT file_path, sha256, mtime_ns FROM file_hashes WHERE repo_id = ?",
                (repo_id,),
            ).fetchall()
            return {r["file_path"]: (r["sha256"], int(r["mtime_ns"])) for r in rows}

    # ------------------------------------------------------------------
    # Multi-Repo Federated Workspaces (V1.0)
    # ------------------------------------------------------------------
    def upsert_workspace(
        self,
        workspace_id: str,
        name: str,
        repo_ids: list[str],
        description: str = "",
    ) -> dict[str, Any]:
        now = utc_now_iso()
        with self.connection() as conn:
            existing = conn.execute("SELECT created_at FROM workspaces WHERE id = ?", (workspace_id,)).fetchone()
            created = existing["created_at"] if existing else now
            conn.execute(
                """
                INSERT OR REPLACE INTO workspaces (id, name, description, repo_ids_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (workspace_id, name, description, json.dumps(repo_ids), created, now),
            )
        return self.get_workspace(workspace_id) or {}

    def get_workspace(self, workspace_id: str) -> dict[str, Any] | None:
        with self.connection() as conn:
            r = conn.execute("SELECT * FROM workspaces WHERE id = ?", (workspace_id,)).fetchone()
            if not r:
                return None
            return {
                "id": r["id"],
                "name": r["name"],
                "description": r["description"],
                "repo_ids": json.loads(r["repo_ids_json"] or "[]"),
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
            }

    def list_workspaces(self) -> list[dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute("SELECT * FROM workspaces ORDER BY updated_at DESC").fetchall()
            return [
                {
                    "id": r["id"],
                    "name": r["name"],
                    "description": r["description"],
                    "repo_ids": json.loads(r["repo_ids_json"] or "[]"),
                    "created_at": r["created_at"],
                    "updated_at": r["updated_at"],
                }
                for r in rows
            ]

    def delete_workspace(self, workspace_id: str) -> bool:
        with self.connection() as conn:
            cur = conn.execute("DELETE FROM workspaces WHERE id = ?", (workspace_id,))
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Persisted Drill Attempts & Custom Drill Topics (V1.0)
    # ------------------------------------------------------------------
    def save_drill_attempt(self, attempt: dict[str, Any]) -> None:
        with self.connection() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO drill_attempts (
                    id, repo_id, topic_id, node_id, symbol_name, round_level,
                    user_answer, overall_score, passed, architecture_score,
                    exception_score, code_grounding_score, feedback,
                    missing_points_json, source, model, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    attempt["id"],
                    attempt["repo_id"],
                    attempt["topic_id"],
                    attempt["node_id"],
                    attempt["symbol_name"],
                    int(attempt["round_level"]),
                    attempt["user_answer"],
                    int(attempt["overall_score"]),
                    1 if attempt["passed"] else 0,
                    int(attempt["dimensions"]["architecture"]),
                    int(attempt["dimensions"]["exception_handling"]),
                    int(attempt["dimensions"]["code_grounding"]),
                    attempt["feedback"],
                    json.dumps(attempt.get("missing_points", []), ensure_ascii=False),
                    attempt.get("source", "static_fallback"),
                    attempt.get("model"),
                    attempt.get("created_at") or utc_now_iso(),
                ),
            )

    def list_drill_attempts(self, repo_id: str, limit: int = 80) -> list[dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM drill_attempts
                WHERE repo_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (repo_id, limit),
            ).fetchall()
            return [
                {
                    "id": r["id"],
                    "repo_id": r["repo_id"],
                    "topic_id": r["topic_id"],
                    "node_id": r["node_id"],
                    "symbol_name": r["symbol_name"],
                    "round_level": r["round_level"],
                    "user_answer": r["user_answer"],
                    "overall_score": r["overall_score"],
                    "passed": bool(r["passed"]),
                    "dimensions": {
                        "architecture": r["architecture_score"],
                        "exception_handling": r["exception_score"],
                        "code_grounding": r["code_grounding_score"],
                    },
                    "feedback": r["feedback"],
                    "missing_points": json.loads(r["missing_points_json"] or "[]"),
                    "source": r["source"],
                    "model": r["model"],
                    "created_at": r["created_at"],
                }
                for r in rows
            ]

    def save_custom_drill_topic(self, repo_id: str, topic: dict[str, Any]) -> None:
        with self.connection() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO custom_drill_topics (id, repo_id, node_id, topic_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    topic["id"],
                    repo_id,
                    topic["node_id"],
                    json.dumps(topic, ensure_ascii=False),
                    utc_now_iso(),
                ),
            )

    def list_custom_drill_topics(self, repo_id: str) -> list[dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT topic_json FROM custom_drill_topics WHERE repo_id = ? ORDER BY created_at DESC",
                (repo_id,),
            ).fetchall()
            return [json.loads(r["topic_json"]) for r in rows]
