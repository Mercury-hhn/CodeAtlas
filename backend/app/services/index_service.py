from __future__ import annotations

import hashlib
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.config import settings
from app.db.repository import AtlasRepository, utc_now_iso
from app.parser.graph_builder import build_repository_graph
from app.parser.scanner import ScannedFile, scan_repository
from app.services.graph_service import GraphService


def _compute_file_hashes(scanned: list[ScannedFile]) -> list[tuple[str, str, int]]:
    entries: list[tuple[str, str, int]] = []
    for sf in scanned:
        try:
            st = sf.abs_path.stat()
            raw = sf.abs_path.read_bytes()
            sha = hashlib.sha256(raw).hexdigest()
            entries.append((sf.rel_path, sha, st.st_mtime_ns))
        except OSError:
            continue
    return entries


@dataclass
class IndexProgress:
    repo_id: str
    name: str
    status: str = "indexing"  # pending | indexing | ready | failed
    stage: str = "scanning"   # scanning | parsing | building_graph | persisting | done | failed
    progress: int = 5
    scanned_files: int = 0
    parsed_files: int = 0
    node_count: int = 0
    edge_count: int = 0
    started_at_monotonic: float = field(default_factory=time.perf_counter)
    duration_ms: int = 0
    languages: dict[str, int] = field(default_factory=dict)
    confidence_counts: dict[str, int] = field(default_factory=dict)
    error_message: str | None = None


@dataclass
class WatchState:
    repo_id: str
    active: bool = False
    revision: int = 0
    last_checked_at: str | None = None
    last_synced_at: str | None = None
    last_diff_summary: dict[str, int] = field(default_factory=lambda: {"added": 0, "modified": 0, "deleted": 0})
    stop_event: threading.Event = field(default_factory=threading.Event)


class IndexService:
    """
    Asynchronous repository indexing orchestrator + V1.0 SHA-256 Incremental Sync & Watch Mode.
    Strictly read-only on target repositories.
    """

    def __init__(self, repo: AtlasRepository, graph_service: GraphService) -> None:
        self.repo = repo
        self.graph_service = graph_service
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="codeatlas-index")
        self._lock = threading.RLock()
        self._tasks: dict[str, IndexProgress] = {}
        self._watches: dict[str, WatchState] = {}

    def start_indexing(self, root_path: str, name: str | None = None) -> dict[str, Any]:
        resolved = Path(root_path).resolve()
        if not resolved.exists() or not resolved.is_dir():
            raise FileNotFoundError(f"Repository directory does not exist: {root_path}")

        norm_root = resolved.as_posix()
        display_name = (name or "").strip() or resolved.name
        new_id = uuid.uuid4().hex[:12]
        repo_meta = self.repo.upsert_repo(new_id, display_name, norm_root, status="indexing")
        repo_id = repo_meta["id"]

        with self._lock:
            self._tasks[repo_id] = IndexProgress(
                repo_id=repo_id,
                name=display_name,
                status="indexing",
                stage="scanning",
                progress=5,
            )

        self._executor.submit(self._run_index_job, repo_id, resolved, display_name)
        return {
            "repo_id": repo_id,
            "name": display_name,
            "root_path": norm_root,
            "status": "indexing",
        }

    def index_sync(self, root_path: str, name: str | None = None) -> dict[str, Any]:
        """Synchronous indexing helper for CLI benchmarks and deterministic unit tests."""
        resolved = Path(root_path).resolve()
        if not resolved.exists() or not resolved.is_dir():
            raise FileNotFoundError(f"Repository directory does not exist: {root_path}")

        norm_root = resolved.as_posix()
        display_name = (name or "").strip() or resolved.name
        repo_meta = self.repo.upsert_repo(uuid.uuid4().hex[:12], display_name, norm_root, status="indexing")
        repo_id = repo_meta["id"]
        with self._lock:
            self._tasks[repo_id] = IndexProgress(repo_id=repo_id, name=display_name)
        self._run_index_job(repo_id, resolved, display_name)
        return self.repo.get_repo(repo_id) or repo_meta

    def _run_index_job(self, repo_id: str, root: Path, display_name: str) -> None:
        t0 = time.perf_counter()
        try:
            self._update_task(repo_id, stage="scanning", progress=10)
            scanned = scan_repository(root, max_file_bytes=settings.max_file_bytes)
            self._update_task(
                repo_id,
                stage="parsing",
                progress=22,
                scanned_files=len(scanned),
                duration_ms=int((time.perf_counter() - t0) * 1000),
            )

            def on_parse(done: int, total: int) -> None:
                pct = 22 + int((done / max(1, total)) * 48)
                self._update_task(
                    repo_id,
                    stage="parsing",
                    progress=min(70, pct),
                    parsed_files=done,
                    duration_ms=int((time.perf_counter() - t0) * 1000),
                )

            built = build_repository_graph(repo_id, scanned, root, on_parse_progress=on_parse)
            self._update_task(
                repo_id,
                stage="building_graph",
                progress=82,
                parsed_files=len(scanned),
                node_count=len(built.nodes),
                edge_count=len(built.edges),
                languages=built.languages,
                confidence_counts=built.confidence_counts,
                duration_ms=int((time.perf_counter() - t0) * 1000),
            )

            self._update_task(repo_id, stage="persisting", progress=92)
            node_count, edge_count = self.repo.replace_repo_graph(repo_id, built.nodes, built.edges)
            self.repo.replace_file_hashes(repo_id, _compute_file_hashes(scanned))
            self.repo.replace_tours(repo_id, [])
            self.repo.replace_audit_findings(repo_id, [])
            self.graph_service.put_nx_graph(repo_id, built.nx_graph)

            duration_ms = int((time.perf_counter() - t0) * 1000)
            self.repo.update_repo_status(
                repo_id,
                "ready",
                file_count=built.file_count,
                node_count=node_count,
                edge_count=edge_count,
                languages=built.languages,
                parse_duration_ms=duration_ms,
                indexed_at=utc_now_iso(),
            )
            self._update_task(
                repo_id,
                status="ready",
                stage="done",
                progress=100,
                scanned_files=built.file_count,
                parsed_files=built.file_count,
                node_count=node_count,
                edge_count=edge_count,
                languages=built.languages,
                confidence_counts=built.confidence_counts,
                duration_ms=duration_ms,
            )
        except Exception as exc:
            duration_ms = int((time.perf_counter() - t0) * 1000)
            err = f"{type(exc).__name__}: {exc}"
            self.repo.update_repo_status(
                repo_id,
                "failed",
                error_message=err,
                parse_duration_ms=duration_ms,
            )
            self._update_task(
                repo_id,
                status="failed",
                stage="failed",
                progress=100,
                duration_ms=duration_ms,
                error_message=err,
            )

    # ------------------------------------------------------------------
    # V1.0 SHA-256 Incremental Sync & Read-Only Watch Mode
    # ------------------------------------------------------------------
    def incremental_sync(self, repo_id: str) -> dict[str, Any]:
        """
        Fast SHA-256 hash comparison against stored file_hashes:
        - Returns immediately in milliseconds if 0 files changed on disk!
        - Rebuilds graph & updates SQLite + NetworkX cache cleanly when files changed.
        """
        t0 = time.perf_counter()
        repo_meta = self.repo.get_repo(repo_id)
        if not repo_meta:
            raise KeyError(f"Repository not found: {repo_id}")

        root = Path(repo_meta["root_path"]).resolve()
        if not root.is_dir():
            raise FileNotFoundError(f"Repository directory missing: {root}")

        stored = self.repo.get_file_hashes(repo_id)
        scanned = scan_repository(root, max_file_bytes=settings.max_file_bytes)

        added: list[str] = []
        modified: list[str] = []
        deleted: list[str] = []
        new_hashes: list[tuple[str, str, int]] = []
        current_paths: set[str] = set()

        for sf in scanned:
            current_paths.add(sf.rel_path)
            try:
                st = sf.abs_path.stat()
                prev = stored.get(sf.rel_path)
                if prev is not None and prev[1] == st.st_mtime_ns:
                    # Fast-path mtime unchanged
                    new_hashes.append((sf.rel_path, prev[0], prev[1]))
                    continue
                sha = hashlib.sha256(sf.abs_path.read_bytes()).hexdigest()
                new_hashes.append((sf.rel_path, sha, st.st_mtime_ns))
                if prev is None:
                    added.append(sf.rel_path)
                elif prev[0] != sha:
                    modified.append(sf.rel_path)
            except OSError:
                continue

        for old_path in stored:
            if old_path not in current_paths:
                deleted.append(old_path)

        # If hashes were never seeded (legacy V0.1/V0.2 indexed repo), seed baseline cleanly without unnecessary rebuild
        if not stored and repo_meta["status"] == "ready":
            self.repo.replace_file_hashes(repo_id, new_hashes)
            dur = int((time.perf_counter() - t0) * 1000)
            return {
                "repo_id": repo_id,
                "changed": False,
                "baseline_seeded": True,
                "added": [],
                "modified": [],
                "deleted": [],
                "duration_ms": dur,
                "revision": self._bump_watch_meta(repo_id, changed=False),
            }

        changed = bool(added or modified or deleted)
        if not changed:
            dur = int((time.perf_counter() - t0) * 1000)
            return {
                "repo_id": repo_id,
                "changed": False,
                "added": [],
                "modified": [],
                "deleted": [],
                "duration_ms": dur,
                "revision": self._bump_watch_meta(repo_id, changed=False),
            }

        built = build_repository_graph(repo_id, scanned, root)
        node_count, edge_count = self.repo.replace_repo_graph(repo_id, built.nodes, built.edges)
        self.repo.replace_file_hashes(repo_id, new_hashes)
        self.repo.replace_tours(repo_id, [])
        self.repo.replace_audit_findings(repo_id, [])
        self.graph_service.put_nx_graph(repo_id, built.nx_graph)

        dur = int((time.perf_counter() - t0) * 1000)
        self.repo.update_repo_status(
            repo_id,
            "ready",
            file_count=built.file_count,
            node_count=node_count,
            edge_count=edge_count,
            languages=built.languages,
            parse_duration_ms=dur,
            indexed_at=utc_now_iso(),
        )
        rev = self._bump_watch_meta(
            repo_id,
            changed=True,
            diff_summary={"added": len(added), "modified": len(modified), "deleted": len(deleted)},
        )
        return {
            "repo_id": repo_id,
            "changed": True,
            "added": added[:25],
            "modified": modified[:25],
            "deleted": deleted[:25],
            "node_count": node_count,
            "edge_count": edge_count,
            "duration_ms": dur,
            "revision": rev,
        }

    def _bump_watch_meta(
        self,
        repo_id: str,
        *,
        changed: bool,
        diff_summary: dict[str, int] | None = None,
    ) -> int:
        now = utc_now_iso()
        with self._lock:
            ws = self._watches.setdefault(repo_id, WatchState(repo_id=repo_id))
            ws.last_checked_at = now
            if changed:
                ws.revision += 1
                ws.last_synced_at = now
                if diff_summary:
                    ws.last_diff_summary = diff_summary
            return ws.revision

    def start_watch(self, repo_id: str, interval_seconds: float = 2.5) -> dict[str, Any]:
        if not self.repo.get_repo(repo_id):
            raise KeyError(f"Repository not found: {repo_id}")
        with self._lock:
            existing = self._watches.get(repo_id)
            if existing and existing.active:
                return self.get_watch_status(repo_id)
            ws = WatchState(repo_id=repo_id, active=True, revision=existing.revision if existing else 0)
            self._watches[repo_id] = ws

        # Seed file_hashes baseline immediately before starting background loop
        try:
            self.incremental_sync(repo_id)
        except Exception:
            pass

        def _loop() -> None:
            while not ws.stop_event.wait(timeout=max(1.0, interval_seconds)):
                try:
                    self.incremental_sync(repo_id)
                except Exception:
                    continue

        t = threading.Thread(target=_loop, name=f"codeatlas-watch-{repo_id}", daemon=True)
        t.start()
        return self.get_watch_status(repo_id)

    def stop_watch(self, repo_id: str) -> dict[str, Any]:
        with self._lock:
            ws = self._watches.get(repo_id)
            if ws:
                ws.active = False
                ws.stop_event.set()
        return self.get_watch_status(repo_id)

    def get_watch_status(self, repo_id: str) -> dict[str, Any]:
        with self._lock:
            ws = self._watches.get(repo_id)
            if not ws:
                return {
                    "repo_id": repo_id,
                    "active": False,
                    "revision": 0,
                    "last_checked_at": None,
                    "last_synced_at": None,
                    "last_diff_summary": {"added": 0, "modified": 0, "deleted": 0},
                }
            return {
                "repo_id": ws.repo_id,
                "active": ws.active,
                "revision": ws.revision,
                "last_checked_at": ws.last_checked_at,
                "last_synced_at": ws.last_synced_at,
                "last_diff_summary": ws.last_diff_summary,
            }

    def _update_task(self, repo_id: str, **kwargs: Any) -> None:
        with self._lock:
            task = self._tasks.get(repo_id)
            if task is None:
                return
            for k, v in kwargs.items():
                setattr(task, k, v)

    def get_status(self, repo_id: str) -> dict[str, Any]:
        with self._lock:
            task = self._tasks.get(repo_id)
            if task is not None:
                dur = (
                    int((time.perf_counter() - task.started_at_monotonic) * 1000)
                    if task.status == "indexing"
                    else task.duration_ms
                )
                return {
                    "repo_id": task.repo_id,
                    "name": task.name,
                    "status": task.status,
                    "stage": task.stage,
                    "progress": task.progress,
                    "scanned_files": task.scanned_files,
                    "parsed_files": task.parsed_files,
                    "node_count": task.node_count,
                    "edge_count": task.edge_count,
                    "duration_ms": dur,
                    "languages": task.languages,
                    "confidence_counts": task.confidence_counts,
                    "error_message": task.error_message,
                }

        repo_meta = self.repo.get_repo(repo_id)
        if not repo_meta:
            raise KeyError(f"Repository not found: {repo_id}")
        stage = "done" if repo_meta["status"] == "ready" else repo_meta["status"]
        return {
            "repo_id": repo_meta["id"],
            "name": repo_meta["name"],
            "status": repo_meta["status"],
            "stage": stage,
            "progress": 100 if repo_meta["status"] in {"ready", "failed"} else 0,
            "scanned_files": repo_meta["file_count"],
            "parsed_files": repo_meta["file_count"],
            "node_count": repo_meta["node_count"],
            "edge_count": repo_meta["edge_count"],
            "duration_ms": repo_meta["parse_duration_ms"],
            "languages": repo_meta["languages"],
            "confidence_counts": repo_meta["confidence_counts"],
            "error_message": repo_meta["error_message"],
        }
