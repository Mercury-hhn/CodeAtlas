from __future__ import annotations

import re
import subprocess
from collections import deque
from pathlib import Path
from typing import Any

from app.db.repository import AtlasRepository
from app.services.graph_service import GraphService
from app.services.impact_service import ImpactService

HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


class GitImpactService:
    """
    Pure read-only Git Diff -> exact L3 Symbol Blast Radius Analyzer (V0.2).
    Supports:
      - working_tree (uncommitted unstaged + staged diff against HEAD)
      - staged (cached index diff)
      - head_prev (HEAD~1..HEAD last commit diff)
      - custom base..head commit/branch range
    """

    def __init__(
        self,
        repo: AtlasRepository,
        graph_service: GraphService,
        impact_service: ImpactService,
    ) -> None:
        self.repo = repo
        self.graph_service = graph_service
        self.impact_service = impact_service

    @staticmethod
    def _run_git(repo_root: str | Path, args: list[str]) -> tuple[int, str, str]:
        try:
            proc = subprocess.run(
                ["git", "-C", str(repo_root), *args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
            )
            return proc.returncode, proc.stdout, proc.stderr
        except Exception as exc:
            return 1, "", str(exc)

    def _collect_changed_line_ranges(
        self,
        repo_root: str | Path,
        target: str = "working_tree",
        base: str | None = None,
        head: str | None = None,
    ) -> tuple[dict[str, list[tuple[int, int]]], dict[str, Any]]:
        rc, _, err = self._run_git(repo_root, ["rev-parse", "--is-inside-work-tree"])
        if rc != 0:
            raise ValueError(f"当前仓库不是有效的 Git 仓库：{err.strip() or repo_root}")

        if base and head:
            for ref in (base, head):
                clean = ref.strip()
                if clean.startswith("-") or ".." in clean or not re.fullmatch(r"[A-Za-z0-9._/~^@+-]{1,120}", clean):
                    raise ValueError(f"非法的 Git 引用：{ref}")
            diff_args = ["diff", "--unified=0", "--no-color", f"{base.strip()}..{head.strip()}"]
            target_label = f"{base.strip()}..{head.strip()}"
        elif target == "staged":
            diff_args = ["diff", "--cached", "--unified=0", "--no-color"]
            target_label = "staged (暂存区改动)"
        elif target == "head_prev":
            diff_args = ["diff", "--unified=0", "--no-color", "HEAD~1..HEAD"]
            target_label = "HEAD~1..HEAD (最近一次提交)"
        else:
            diff_args = ["diff", "HEAD", "--unified=0", "--no-color"]
            target_label = "working_tree (当前未提交改动)"

        rc, diff_out, diff_err = self._run_git(repo_root, diff_args)
        if rc != 0 and target == "working_tree":
            # Fallback if repo has no HEAD commit yet
            rc, diff_out, diff_err = self._run_git(repo_root, ["diff", "--unified=0", "--no-color"])

        changed_ranges: dict[str, list[tuple[int, int]]] = {}
        current_file: str | None = None
        added_lines = 0
        removed_lines = 0

        for line in diff_out.splitlines():
            if line.startswith("+++ b/"):
                current_file = line[6:].strip().replace("\\", "/")
                changed_ranges.setdefault(current_file, [])
            elif line.startswith("@@") and current_file:
                hm = HUNK_RE.match(line)
                if hm:
                    start = int(hm.group(1))
                    count = int(hm.group(2)) if hm.group(2) is not None else 1
                    end = start + max(0, count - 1)
                    changed_ranges[current_file].append((max(1, start), max(1, end)))
            elif line.startswith("+") and not line.startswith("+++"):
                added_lines += 1
            elif line.startswith("-") and not line.startswith("---"):
                removed_lines += 1

        # Include untracked code files when analyzing working_tree
        if target == "working_tree" and not (base and head):
            rc_st, st_out, _ = self._run_git(repo_root, ["status", "--porcelain"])
            if rc_st == 0:
                for st_line in st_out.splitlines():
                    if st_line.startswith("?? "):
                        rel = st_line[3:].strip().strip('"').replace("\\", "/")
                        changed_ranges.setdefault(rel, [(1, 99999)])

        meta = {
            "target": target,
            "target_label": target_label,
            "changed_files_total": len(changed_ranges),
            "added_lines": added_lines,
            "removed_lines": removed_lines,
            "git_warning": diff_err.strip() if rc != 0 else None,
        }
        return changed_ranges, meta

    def analyze_git_diff(
        self,
        repo_id: str,
        target: str = "working_tree",
        base: str | None = None,
        head: str | None = None,
        depth: int = 3,
        include_heuristic: bool = False,
    ) -> dict[str, Any]:
        repo_meta = self.repo.get_repo(repo_id)
        if not repo_meta:
            raise KeyError(f"Repository not found: {repo_id}")

        changed_ranges, git_meta = self._collect_changed_line_ranges(
            repo_meta["root_path"], target=target, base=base, head=head
        )

        # Map changed file + line ranges -> exact L3 symbols (or fallback to L2 file nodes)
        changed_symbols: list[dict[str, Any]] = []
        changed_symbol_ids: set[str] = set()
        indexed_changed_files: list[str] = []

        for rel_path, ranges in changed_ranges.items():
            file_nodes = self.repo.get_nodes_by_file(repo_id, rel_path)
            if not file_nodes:
                continue
            indexed_changed_files.append(rel_path)
            l3_in_file = [
                n
                for n in file_nodes
                if n["level"] == "L3_SYMBOL" and n["kind"] not in {"table", "cache"}
            ]
            # Prefer specific methods/functions/endpoints whose [start_line, end_line] overlaps any diff hunk
            matched_methods: list[dict[str, Any]] = []
            matched_classes: list[dict[str, Any]] = []
            for sym in l3_in_file:
                s_ln = sym.get("start_line") or 1
                e_ln = sym.get("end_line") or s_ln
                overlaps = any(not (h_end < s_ln or h_start > e_ln) for h_start, h_end in ranges) if ranges else True
                if overlaps:
                    if sym["kind"] in {"method", "function", "endpoint"}:
                        matched_methods.append(sym)
                    else:
                        matched_classes.append(sym)

            chosen = matched_methods or matched_classes
            if not chosen:
                l2_node = next((n for n in file_nodes if n["level"] == "L2_FILE"), None)
                if l2_node:
                    chosen = [l2_node]

            for n in chosen:
                if n["id"] not in changed_symbol_ids:
                    changed_symbol_ids.add(n["id"])
                    changed_symbols.append(n)

        if not changed_symbols:
            return {
                "git": git_meta,
                "indexed_changed_files": indexed_changed_files,
                "changed_symbols": [],
                "origin": None,
                "impacted_nodes": [],
                "edges": [],
                "impacted_endpoints": [],
                "impacted_frontend": [],
                "impacted_tables": [],
                "related_tests": [],
                "untested_warnings": [],
                "summary": {
                    "changed_symbols_count": 0,
                    "affected_nodes": 0,
                    "affected_files": len(indexed_changed_files),
                    "affected_endpoints": 0,
                    "affected_tables": 0,
                    "affected_modules": 0,
                    "related_tests_count": 0,
                    "risk_level": "low",
                    "suggested_commands": [],
                },
            }

        g = self.graph_service.get_nx_graph(repo_id)
        hops: dict[str, int] = {n["id"]: 0 for n in changed_symbols}
        q: deque[tuple[str, int]] = deque((n["id"], 0) for n in changed_symbols)
        impact_edges: dict[str, dict[str, Any]] = {}
        max_nodes = 36

        # Multi-source reverse BFS for upstream impact
        while q and len(hops) < max_nodes:
            curr, dist = q.popleft()
            if dist >= depth or curr not in g:
                continue
            for pred in g.predecessors(curr):
                ed = g.edges[pred, curr]
                if not include_heuristic and ed.get("confidence") == "heuristic":
                    continue
                if ed.get("level") not in {"L3_SYMBOL", "L2_FILE"}:
                    continue
                impact_edges[ed["id"]] = {
                    "id": ed["id"],
                    "repo_id": repo_id,
                    "level": ed["level"],
                    "source_id": pred,
                    "target_id": curr,
                    "kind": ed["kind"],
                    "confidence": ed["confidence"],
                    "weight": ed["weight"],
                    "evidence_file": ed.get("evidence_file"),
                    "evidence_line": ed.get("evidence_line"),
                }
                if pred not in hops:
                    hops[pred] = dist + 1
                    q.append((pred, dist + 1))
                    if len(hops) >= max_nodes:
                        break

        # Also inspect 2-hop downstream data-layer targets (SQL tables & Redis caches touched by the diff!)
        touched_data_ids: set[str] = set()
        dq: deque[tuple[str, int]] = deque((n["id"], 0) for n in changed_symbols)
        d_seen = set(changed_symbol_ids)
        while dq:
            curr, dist = dq.popleft()
            if dist >= 2 or curr not in g:
                continue
            for succ in g.successors(curr):
                ed = g.edges[curr, succ]
                if ed.get("level") != "L3_SYMBOL":
                    continue
                s_kind = g.nodes[succ].get("kind")
                if s_kind in {"table", "cache"}:
                    touched_data_ids.add(succ)
                    impact_edges[ed["id"]] = {
                        "id": ed["id"],
                        "repo_id": repo_id,
                        "level": ed["level"],
                        "source_id": curr,
                        "target_id": succ,
                        "kind": ed["kind"],
                        "confidence": ed["confidence"],
                        "weight": ed["weight"],
                        "evidence_file": ed.get("evidence_file"),
                        "evidence_line": ed.get("evidence_line"),
                    }
                elif succ not in d_seen and dist < 1:
                    d_seen.add(succ)
                    dq.append((succ, dist + 1))

        all_nodes = self.repo.get_nodes_by_ids(repo_id, set(hops.keys()) | touched_data_ids)
        node_by_id = {n["id"]: n for n in all_nodes}

        # Discover related tests via stem/import matching on all impacted files
        impacted_files = {n["file_path"] for n in all_nodes if n.get("file_path") and not n.get("is_test")}
        impacted_stems = {
            fp.rsplit("/", 1)[-1].rsplit(".", 1)[0].removesuffix("Impl").lower()
            for fp in impacted_files
        }
        related_tests_map: dict[str, dict[str, Any]] = {
            n["id"]: n for n in all_nodes if n.get("is_test")
        }
        all_l2 = self.repo.get_nodes_by_level(repo_id, "L2_FILE")
        added_tests = 0
        for fnode in all_l2:
            if not fnode.get("is_test") or added_tests >= 8:
                continue
            if fnode["id"] in related_tests_map or any(
                t.get("file_path") == fnode.get("file_path") for t in related_tests_map.values()
            ):
                continue
            if any(len(st) >= 6 and st in fnode["name"].lower() for st in impacted_stems):
                related_tests_map[fnode["id"]] = fnode
                hops[fnode["id"]] = -1
                node_by_id[fnode["id"]] = fnode
                added_tests += 1
                first_origin_id = changed_symbols[0]["id"]
                eid = f"git-test-{fnode['id']}-{first_origin_id}"
                impact_edges[eid] = {
                    "id": eid,
                    "repo_id": repo_id,
                    "level": "L3_SYMBOL",
                    "source_id": fnode["id"],
                    "target_id": first_origin_id,
                    "kind": "TESTS",
                    "confidence": "inferred",
                    "weight": 1,
                    "evidence_file": fnode.get("file_path"),
                    "evidence_line": 1,
                }

        impacted_list: list[dict[str, Any]] = []
        impacted_endpoints: list[dict[str, Any]] = []
        impacted_frontend: list[dict[str, Any]] = []
        impacted_tables: list[dict[str, Any]] = []
        affected_modules: set[str] = set()

        for nid, hop in sorted(hops.items(), key=lambda kv: (99 if kv[1] == -1 else kv[1], node_by_id.get(kv[0], {}).get("name", ""))):
            n = node_by_id.get(nid)
            if not n:
                continue
            role = (
                "origin"
                if hop == 0
                else "test"
                if (hop == -1 or n.get("is_test"))
                else "endpoint"
                if n["kind"] == "endpoint"
                else "direct_caller"
                if hop == 1
                else "indirect_caller"
            )
            mod_name = str(n.get("metadata", {}).get("module_name") or "")
            if mod_name:
                affected_modules.add(mod_name)
            item = {
                "id": n["id"],
                "name": n["name"],
                "qualified_name": n["qualified_name"],
                "level": n["level"],
                "kind": n["kind"],
                "language": n.get("language"),
                "file_path": n.get("file_path"),
                "start_line": n.get("start_line"),
                "end_line": n.get("end_line"),
                "hop": hop,
                "role": role,
                "is_test": bool(n.get("is_test")) or role == "test",
                "module_name": mod_name,
                "route": n.get("metadata", {}).get("route"),
                "http_method": n.get("metadata", {}).get("http_method"),
                "loc": n.get("loc", 0),
                "metadata": n.get("metadata", {}),
            }
            impacted_list.append(item)
            if n["kind"] == "endpoint":
                impacted_endpoints.append(item)
            if n.get("language") in {"vue", "typescript", "javascript"} and not item["is_test"] and role != "origin":
                impacted_frontend.append(item)

        for did in touched_data_ids:
            dn = node_by_id.get(did)
            if dn:
                impacted_tables.append(
                    {
                        "id": dn["id"],
                        "name": dn["name"],
                        "kind": dn["kind"],
                        "language": dn.get("language"),
                        "file_path": dn.get("file_path"),
                    }
                )

        related_tests = [i for i in impacted_list if i["role"] == "test"]
        untested_warnings: list[str] = []
        if impacted_tables and not related_tests:
            t_names = ", ".join(t["name"] for t in impacted_tables[:4])
            untested_warnings.append(
                f"高危警示：本次 Git 改动触及底层数据表/缓存 ({t_names})，但未自动命中任何关联回归测试！"
            )
        if impacted_endpoints and not related_tests:
            untested_warnings.append(
                f"接口回归警示：本次改动波及 {len(impacted_endpoints)} 个对外接口，但缺少自动命中的回归用例。"
            )

        risk_level = (
            "high"
            if (len(impacted_endpoints) >= 2 or len(impacted_tables) >= 1 or len(impacted_files) >= 5)
            else "medium"
            if len(changed_symbols) >= 2
            else "low"
        )

        suggested_commands = ImpactService._suggest_regression_commands(related_tests)
        primary_origin = next((i for i in impacted_list if i["role"] == "origin"), impacted_list[0])

        return {
            "git": git_meta,
            "indexed_changed_files": indexed_changed_files,
            "changed_symbols": [i for i in impacted_list if i["role"] == "origin"],
            "origin": primary_origin,
            "depth": depth,
            "include_heuristic": include_heuristic,
            "impacted_nodes": impacted_list,
            "edges": list(impact_edges.values()),
            "impacted_endpoints": impacted_endpoints,
            "impacted_frontend": impacted_frontend,
            "impacted_tables": impacted_tables,
            "related_tests": related_tests,
            "untested_warnings": untested_warnings,
            "summary": {
                "changed_symbols_count": len(changed_symbols),
                "affected_nodes": sum(1 for i in impacted_list if i["role"] not in {"origin", "test"}),
                "affected_files": len(impacted_files),
                "affected_endpoints": len(impacted_endpoints),
                "affected_tables": len(impacted_tables),
                "affected_modules": len(affected_modules),
                "related_tests_count": len(related_tests),
                "risk_level": risk_level,
                "suggested_commands": suggested_commands,
            },
        }
