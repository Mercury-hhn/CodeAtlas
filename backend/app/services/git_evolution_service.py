from __future__ import annotations

import math
import re
import subprocess
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from app.db.repository import AtlasRepository
from app.parser.base import ParsedFile, make_stable_id
from app.parser.data_layer_parser import parse_lua_script, parse_mybatis_xml
from app.parser.java_parser import parse_java
from app.parser.python_parser import parse_python
from app.parser.scanner import SUPPORTED_EXTENSIONS, is_test_file
from app.parser.ts_vue_parser import parse_ts_js, parse_vue_sfc
from app.services.graph_service import GraphService

BRANCH_PATTERNS: list[tuple[str, str, re.Pattern[str]]] = [
    ("rollback", "事务/状态回滚补偿", re.compile(r"\b(rollback|compensat|releaseStock|refund|revert)\w*", re.I)),
    ("rate_limit", "限流 / 拦截降级", re.compile(r"\b(rate_?limit|RATE_LIMITED|BLOCK|block|guardrail|circuit|breaker|recordFailure)\w*", re.I)),
    ("fallback", "兜底 / 降级返回", re.compile(r"\b(fallback|degrade|buildEmpty|buildDeterministic|defaultResponse)\w*", re.I)),
    ("catch", "异常捕获处理", re.compile(r"\b(catch\s*\(|except\s+[A-Za-z0-9_.,\s]*:)")),
    ("throw", "业务异常抛出", re.compile(r"\b(throw\s+new\s+[A-Za-z0-9_]+|raise\s+[A-Za-z0-9_]+)")),
]


def extract_error_branches_from_source(
    repo_root: str | Path,
    rel_path: str | None,
    start_line: int | None,
    end_line: int | None,
) -> list[dict[str, Any]]:
    """
    Scan a symbol's real source slice on disk to extract concrete exception,
    rollback, rate-limit, and fallback guard branches with exact line numbers.
    """
    if not rel_path or not start_line:
        return []
    full = Path(repo_root) / rel_path
    if not full.is_file():
        return []
    try:
        lines = full.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return []
    s = max(1, int(start_line))
    e = min(len(lines), int(end_line or (s + 45)), s + 90)
    found: list[dict[str, Any]] = []
    seen_kinds: set[str] = set()
    for ln in range(s, e + 1):
        txt = lines[ln - 1].strip()
        if not txt or txt.startswith(("//", "#", "*")):
            continue
        for kind, label, pat in BRANCH_PATTERNS:
            if kind in seen_kinds:
                continue
            m = pat.search(txt)
            if m:
                seen_kinds.add(kind)
                snippet = txt[:58] + ("…" if len(txt) > 58 else "")
                found.append(
                    {
                        "kind": kind,
                        "label": label,
                        "line": ln,
                        "snippet": snippet,
                        "file_path": rel_path,
                    }
                )
                break
        if len(found) >= 2:
            break
    return found


def _detect_language(rel_path: str) -> str | None:
    norm = rel_path.replace("\\", "/")
    low = norm.lower()
    if any(low.endswith(p) for p in (".min.js", ".bundle.js", ".d.ts")):
        return None
    ext = Path(norm).suffix.lower()
    if ext in SUPPORTED_EXTENSIONS:
        return SUPPORTED_EXTENSIONS[ext]
    if ext == ".xml" and ("dao" in low or "mapper" in low):
        return "xml"
    return None


def _parse_content(rel_path: str, language: str, text: str) -> ParsedFile:
    if language == "java":
        return parse_java(rel_path, text)
    if language == "python":
        return parse_python(rel_path, text)
    if language == "vue":
        return parse_vue_sfc(rel_path, text)
    if language == "xml":
        return parse_mybatis_xml(rel_path, text)
    if language == "lua":
        return parse_lua_script(rel_path, text)
    return parse_ts_js(rel_path, text)


class GitEvolutionService:
    """
    V0.4 Pure Read-Only Git Evolution, Commit Architecture Diff, PR Architecture Gate & Churn Hotspots.
    NEVER runs `git checkout` or modifies the user's working tree!
    Reads historical file snapshots purely in memory via `git show <rev>:<rel_path>`.
    """

    def __init__(self, repo: AtlasRepository, graph_service: GraphService) -> None:
        self.repo = repo
        self.graph_service = graph_service

    @staticmethod
    def _run_git(repo_root: str | Path, args: list[str], timeout: int = 20) -> tuple[int, str, str]:
        try:
            proc = subprocess.run(
                ["git", "-C", str(repo_root), *args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
            )
            return proc.returncode, proc.stdout, proc.stderr
        except Exception as exc:
            return 1, "", str(exc)

    def _ensure_git_repo(self, repo_id: str) -> dict[str, Any]:
        repo_meta = self.repo.get_repo(repo_id)
        if not repo_meta:
            raise KeyError(f"Repository not found: {repo_id}")
        rc, _, err = self._run_git(repo_meta["root_path"], ["rev-parse", "--is-inside-work-tree"])
        if rc != 0:
            raise ValueError(f"当前仓库不是有效的 Git 仓库：{err.strip() or repo_meta['root_path']}")
        return repo_meta

    @staticmethod
    def _validate_git_ref(ref: str) -> str:
        clean = (ref or "").strip()
        if not clean:
            raise ValueError("Git 引用不能为空。")
        if clean.startswith("-") or ".." in clean or "\x00" in clean:
            raise ValueError(f"非法的 Git 引用：{ref}")
        if not re.fullmatch(r"[A-Za-z0-9._/~^@+-]{1,120}", clean):
            raise ValueError(f"非法的 Git 引用字符：{ref}")
        return clean

    def _read_file_at_ref(self, repo_root: str | Path, ref: str, rel_path: str) -> str | None:
        if ref == "WORKING_TREE":
            root_resolved = Path(repo_root).resolve()
            full = (root_resolved / rel_path).resolve()
            if not full.is_relative_to(root_resolved) or not full.is_file():
                return None
            try:
                return full.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                return None
        safe_ref = self._validate_git_ref(ref)
        rc, out, _ = self._run_git(repo_root, ["show", f"{safe_ref}:{rel_path}"])
        if rc != 0:
            return None
        return out

    # ------------------------------------------------------------------
    # 1. Commit Timeline
    # ------------------------------------------------------------------
    def list_commits(self, repo_id: str, limit: int = 40) -> dict[str, Any]:
        repo_meta = self._ensure_git_repo(repo_id)
        root = repo_meta["root_path"]

        rc_br, br_out, _ = self._run_git(root, ["rev-parse", "--abbrev-ref", "HEAD"])
        branch = br_out.strip() if rc_br == 0 else "HEAD"

        rc_st, st_out, _ = self._run_git(root, ["status", "--porcelain"])
        dirty_files = [ln for ln in st_out.splitlines() if ln.strip()] if rc_st == 0 else []

        rc, log_out, _ = self._run_git(
            root,
            [
                "log",
                f"-n{limit}",
                "--date=short",
                "--shortstat",
                "--pretty=format:__C__|%H|%h|%ad|%an|%s|%D",
            ],
        )

        commits: list[dict[str, Any]] = []
        current: dict[str, Any] | None = None
        stat_re = re.compile(
            r"(?:(\d+)\s+files?\s+changed)?(?:,\s*(\d+)\s+insertions?\(\+\))?(?:,\s*(\d+)\s+deletions?\(-\))?"
        )

        for raw in log_out.splitlines():
            line = raw.strip()
            if not line:
                continue
            if line.startswith("__C__|"):
                if current:
                    commits.append(current)
                parts = line.split("|", 6)
                current = {
                    "hash": parts[1],
                    "short_hash": parts[2],
                    "date": parts[3],
                    "author": parts[4],
                    "subject": parts[5],
                    "refs": parts[6].strip() if len(parts) > 6 else "",
                    "files_changed": 0,
                    "insertions": 0,
                    "deletions": 0,
                    "is_working_tree": False,
                }
            elif current and "changed" in line:
                m = stat_re.search(line)
                if m:
                    current["files_changed"] = int(m.group(1) or 0)
                    current["insertions"] = int(m.group(2) or 0)
                    current["deletions"] = int(m.group(3) or 0)

        if current:
            commits.append(current)

        # Recommend smart default pair (prefer latest commit with code changes vs its parent, or HEAD vs WORKING_TREE)
        default_base = commits[1]["short_hash"] if len(commits) >= 2 else (commits[0]["short_hash"] if commits else "")
        default_head = commits[0]["short_hash"] if commits else "WORKING_TREE"
        if dirty_files and commits:
            default_base = commits[0]["short_hash"]
            default_head = "WORKING_TREE"
        else:
            # Find first commit in recent 12 with >0 changed files and a parent
            for idx, c in enumerate(commits[:-1][:12]):
                if c["files_changed"] > 0:
                    default_head = c["short_hash"]
                    default_base = commits[idx + 1]["short_hash"]
                    break

        return {
            "repo_id": repo_id,
            "repo_name": repo_meta["name"],
            "branch": branch,
            "has_working_tree_changes": len(dirty_files) > 0,
            "working_tree_changed_count": len(dirty_files),
            "default_base": default_base,
            "default_head": default_head,
            "commits": commits,
            "total": len(commits),
        }

    # ------------------------------------------------------------------
    # 2. Visual Commit Architecture Diff + PR Architecture Gate
    # ------------------------------------------------------------------
    def compare_commits(
        self,
        repo_id: str,
        base_ref: str,
        head_ref: str = "HEAD",
    ) -> dict[str, Any]:
        repo_meta = self._ensure_git_repo(repo_id)
        root = repo_meta["root_path"]

        if not base_ref or not head_ref:
            raise ValueError("必须指定 base 与 head 两个对比版本引用。")
        if base_ref != "WORKING_TREE":
            base_ref = self._validate_git_ref(base_ref)
        if head_ref != "WORKING_TREE":
            head_ref = self._validate_git_ref(head_ref)

        def commit_meta(ref: str) -> dict[str, str]:
            if ref == "WORKING_TREE":
                return {"ref": "WORKING_TREE", "short_hash": "WORKING_TREE", "date": "当前工作区", "author": "local", "subject": "未提交工作区改动"}
            rc, out, err = self._run_git(root, ["show", "-s", "--date=short", "--pretty=format:%H|%h|%ad|%an|%s", ref])
            if rc != 0 or not out.strip():
                raise ValueError(f"无法解析 Git 提交引用 `{ref}`：{err.strip()}")
            parts = out.strip().split("|", 4)
            return {
                "ref": ref,
                "hash": parts[0],
                "short_hash": parts[1],
                "date": parts[2],
                "author": parts[3],
                "subject": parts[4] if len(parts) > 4 else "",
            }

        base_info = commit_meta(base_ref)
        head_info = commit_meta(head_ref)

        diff_range = [base_ref] if head_ref == "WORKING_TREE" else [base_ref, head_ref]
        rc_ns, ns_out, ns_err = self._run_git(root, ["diff", "--name-status", "--no-renames", *diff_range])
        if rc_ns != 0:
            raise ValueError(f"git diff 执行失败：{ns_err.strip()}")

        rc_num, num_out, _ = self._run_git(root, ["diff", "--numstat", "--no-renames", *diff_range])
        numstat: dict[str, tuple[int, int]] = {}
        for ln in num_out.splitlines():
            parts = ln.split("\t")
            if len(parts) == 3:
                ins = int(parts[0]) if parts[0].isdigit() else 0
                dels = int(parts[1]) if parts[1].isdigit() else 0
                numstat[parts[2].replace("\\", "/")] = (ins, dels)

        changed_entries: list[tuple[str, str]] = []
        for ln in ns_out.splitlines():
            if not ln.strip():
                continue
            parts = ln.split("\t", 1)
            if len(parts) == 2:
                changed_entries.append((parts[0].strip()[:1], parts[1].strip().replace("\\", "/")))

        # Include untracked files when comparing against WORKING_TREE
        if head_ref == "WORKING_TREE":
            rc_st, st_out, _ = self._run_git(root, ["status", "--porcelain"])
            seen_paths = {p for _, p in changed_entries}
            if rc_st == 0:
                for st_ln in st_out.splitlines():
                    if st_ln.startswith("?? "):
                        rel = st_ln[3:].strip().strip('"').replace("\\", "/")
                        if rel not in seen_paths:
                            changed_entries.append(("A", rel))

        # Prioritize production code files (and highest churn first) before docs/config/test files!
        def _entry_priority(item: tuple[str, str]) -> tuple[int, int, int, str]:
            _sc, rp = item
            lang = _detect_language(rp)
            is_t = is_test_file(rp)
            ins, dels = numstat.get(rp, (0, 0))
            return (0 if (lang and not is_t) else 1 if lang else 2, -(ins + dels), 0 if not rp.startswith(".") else 1, rp)

        changed_entries.sort(key=_entry_priority)

        # Index existing repo L2 file metadata for fan-in / module enrichment
        l2_nodes = self.repo.get_nodes_by_level(repo_id, "L2_FILE")
        l2_by_path = {n["file_path"]: n for n in l2_nodes if n.get("file_path")}
        l2_by_stem: dict[str, dict[str, Any]] = {}
        for n in l2_nodes:
            stem = n["name"].rsplit(".", 1)[0].lower()
            l2_by_stem.setdefault(stem, n)

        all_changed_files_summary: list[dict[str, Any]] = []
        changed_code_files: list[dict[str, Any]] = []
        changed_test_files: list[str] = []

        symbol_diffs: list[dict[str, Any]] = []
        api_diffs: list[dict[str, Any]] = []
        table_diffs: list[dict[str, Any]] = []
        edge_diffs: list[dict[str, Any]] = []

        # Graph diff containers
        diff_nodes: dict[str, dict[str, Any]] = {}
        diff_edges: dict[str, dict[str, Any]] = {}

        # Gate trackers
        new_layer_violations: list[str] = []
        new_bidirectional_pairs: list[str] = []
        untouched_write_apis: list[str] = []
        breaking_apis: list[str] = []
        high_fanin_files_touched: list[dict[str, Any]] = []

        # Track directed file->target relationships in base vs head across changed files
        base_dep_pairs: set[tuple[str, str]] = set()
        head_dep_pairs: set[tuple[str, str]] = set()

        # Cap AST diff parsing at 60 code files for snappy <1.5s latency on giant commits
        code_parsed_count = 0
        for status_code, rel_path in changed_entries:
            ins, dels = numstat.get(rel_path, (0, 0))
            status = "added" if status_code == "A" else "removed" if status_code == "D" else "modified"
            lang = _detect_language(rel_path)
            is_test = is_test_file(rel_path)
            if is_test:
                changed_test_files.append(rel_path)

            l2_meta = l2_by_path.get(rel_path)
            fan_in = int((l2_meta or {}).get("metadata", {}).get("in_degree", 0))
            mod_name = str((l2_meta or {}).get("metadata", {}).get("module_name") or (rel_path.split("/")[0] if "/" in rel_path else "root"))

            f_entry = {
                "path": rel_path,
                "name": rel_path.rsplit("/", 1)[-1],
                "status": status,
                "language": lang or Path(rel_path).suffix.lstrip(".") or "text",
                "is_test": is_test,
                "is_code": lang is not None,
                "module": mod_name,
                "fan_in": fan_in,
                "insertions": ins,
                "deletions": dels,
                "symbols_added": 0,
                "symbols_removed": 0,
                "symbols_modified": 0,
            }
            all_changed_files_summary.append(f_entry)

            if not lang or code_parsed_count >= 60:
                continue
            code_parsed_count += 1
            changed_code_files.append(f_entry)

            if fan_in >= 6 and not is_test:
                high_fanin_files_touched.append({"path": rel_path, "name": f_entry["name"], "fan_in": fan_in, "status": status})

            base_txt = None if status == "added" else self._read_file_at_ref(root, base_ref, rel_path)
            head_txt = None if status == "removed" else self._read_file_at_ref(root, head_ref, rel_path)

            base_pf = _parse_content(rel_path, lang, base_txt) if base_txt is not None else None
            head_pf = _parse_content(rel_path, lang, head_txt) if head_txt is not None else None

            # Register changed file node in diff graph
            file_node_id = make_stable_id("diff-file", rel_path)
            diff_nodes[file_node_id] = {
                "id": file_node_id,
                "name": f_entry["name"],
                "qualified_name": rel_path,
                "file_path": rel_path,
                "kind": "test" if is_test else ("endpoint" if "controller" in f_entry["name"].lower() else "file"),
                "language": lang,
                "module": mod_name,
                "status": status,
                "fan_in": fan_in,
                "insertions": ins,
                "deletions": dels,
                "is_changed_file": True,
            }

            # --- A. Symbol-Level AST Diff ---
            def sym_map(pf: ParsedFile | None) -> dict[str, Any]:
                if not pf:
                    return {}
                out: dict[str, Any] = {}
                for s in pf.symbols:
                    if s.kind in {"class", "interface", "enum"} and len(pf.symbols) > 1:
                        continue
                    key = s.qualified_name or s.name
                    out[key] = s
                return out

            b_syms = sym_map(base_pf)
            h_syms = sym_map(head_pf)

            for skey in sorted(set(b_syms.keys()) | set(h_syms.keys())):
                bs = b_syms.get(skey)
                hs = h_syms.get(skey)
                if bs is None and hs is not None:
                    f_entry["symbols_added"] += 1
                    item = {
                        "id": make_stable_id("diff-sym", rel_path, skey),
                        "name": hs.name,
                        "qualified_name": skey,
                        "kind": hs.kind,
                        "file_path": rel_path,
                        "status": "added",
                        "base_loc": 0,
                        "head_loc": max(1, hs.end_line - hs.start_line + 1),
                        "start_line": hs.start_line,
                        "route": hs.route,
                        "http_method": hs.http_method,
                    }
                    symbol_diffs.append(item)
                    if hs.kind == "endpoint":
                        api_diffs.append({**item, "breaking": False})
                elif hs is None and bs is not None:
                    f_entry["symbols_removed"] += 1
                    item = {
                        "id": make_stable_id("diff-sym", rel_path, skey),
                        "name": bs.name,
                        "qualified_name": skey,
                        "kind": bs.kind,
                        "file_path": rel_path,
                        "status": "removed",
                        "base_loc": max(1, bs.end_line - bs.start_line + 1),
                        "head_loc": 0,
                        "start_line": bs.start_line,
                        "route": bs.route,
                        "http_method": bs.http_method,
                    }
                    symbol_diffs.append(item)
                    if bs.kind == "endpoint":
                        api_diffs.append({**item, "breaking": True})
                        breaking_apis.append(f"删除接口 {bs.http_method or 'ANY'} {bs.route or bs.name} ({f_entry['name']})")
                elif bs is not None and hs is not None:
                    b_loc = max(1, bs.end_line - bs.start_line + 1)
                    h_loc = max(1, hs.end_line - hs.start_line + 1)
                    sig_changed = (bs.signature or "") != (hs.signature or "") or (bs.route or "") != (hs.route or "")
                    b_slice = "\n".join((base_txt or "").splitlines()[bs.start_line - 1 : bs.end_line])
                    h_slice = "\n".join((head_txt or "").splitlines()[hs.start_line - 1 : hs.end_line])
                    if b_slice != h_slice:
                        f_entry["symbols_modified"] += 1
                        item = {
                            "id": make_stable_id("diff-sym", rel_path, skey),
                            "name": hs.name,
                            "qualified_name": skey,
                            "kind": hs.kind,
                            "file_path": rel_path,
                            "status": "modified",
                            "base_loc": b_loc,
                            "head_loc": h_loc,
                            "start_line": hs.start_line,
                            "route": hs.route,
                            "http_method": hs.http_method,
                            "signature_changed": sig_changed,
                        }
                        symbol_diffs.append(item)
                        if hs.kind == "endpoint":
                            is_brk = (bs.route or "") != (hs.route or "") or (bs.http_method or "") != (hs.http_method or "")
                            api_diffs.append({**item, "breaking": is_brk})
                            if is_brk:
                                breaking_apis.append(
                                    f"路由变更 {bs.http_method or 'ANY'} {bs.route} → {hs.http_method or 'ANY'} {hs.route}"
                                )

            # --- B. Dependency & Data-Layer Edge Diff ---
            def extract_file_deps(pf: ParsedFile | None) -> dict[tuple[str, str], dict[str, Any]]:
                deps: dict[tuple[str, str], dict[str, Any]] = {}
                if not pf:
                    return deps
                # 1. Imports -> local repo modules/files
                for imp in pf.imports:
                    candidates = [imp.imported_name, imp.module]
                    for raw_t in candidates:
                        if not raw_t:
                            continue
                        last_seg = raw_t.strip().replace("\\", "/").split("/")[-1].split(".")[-1].lower()
                        if not last_seg or len(last_seg) < 3:
                            continue
                        matched = l2_by_stem.get(last_seg)
                        if matched and matched["file_path"] != rel_path:
                            key = (matched["file_path"], "IMPORTS")
                            deps[key] = {
                                "target_id": make_stable_id("diff-file", matched["file_path"]),
                                "target_name": matched["name"],
                                "target_path": matched["file_path"],
                                "target_kind": "file",
                                "target_lang": matched.get("language") or "mix",
                                "target_module": str(matched.get("metadata", {}).get("module_name") or ""),
                                "kind": "IMPORTS",
                                "line": imp.line,
                            }
                            break
                # 1b. Class field type references (catches same-package Java dependencies!)
                for sym in pf.symbols:
                    for ftype in sym.fields.values():
                        stem = ftype.split("<")[0].strip().lower()
                        matched = l2_by_stem.get(stem)
                        if matched and matched["file_path"] != rel_path:
                            key = (matched["file_path"], "IMPORTS")
                            if key not in deps:
                                deps[key] = {
                                    "target_id": make_stable_id("diff-file", matched["file_path"]),
                                    "target_name": matched["name"],
                                    "target_path": matched["file_path"],
                                    "target_kind": "file",
                                    "target_lang": matched.get("language") or "mix",
                                    "target_module": str(matched.get("metadata", {}).get("module_name") or ""),
                                    "kind": "IMPORTS",
                                    "line": sym.start_line,
                                }
                # 2. SQL Table & Redis writes/reads
                for dop in pf.data_ops:
                    kind = "WRITES" if dop.op.upper() == "WRITES" else "READS"
                    tname = dop.target_name
                    tkey = (f"data:{tname}", kind)
                    deps[tkey] = {
                        "target_id": make_stable_id("diff-data", tname),
                        "target_name": tname,
                        "target_path": None,
                        "target_kind": dop.target_kind if dop.target_kind in {"table", "cache"} else ("cache" if tname.startswith("redis:") else "table"),
                        "target_lang": "redis" if dop.target_kind == "cache" or tname.startswith("redis:") else "sql",
                        "target_module": "data-layer",
                        "kind": kind,
                        "line": dop.line,
                    }
                # 3. Frontend HTTP API calls
                for hc in pf.url_references:
                    route_lbl = f"{(hc.http_method or 'HTTP').upper()} {hc.url_path}"
                    tkey = (f"api:{route_lbl}", "CALLS_API")
                    deps[tkey] = {
                        "target_id": make_stable_id("diff-api", route_lbl),
                        "target_name": route_lbl,
                        "target_path": None,
                        "target_kind": "endpoint",
                        "target_lang": "http",
                        "target_module": "http-api",
                        "kind": "CALLS_API",
                        "line": hc.line,
                    }
                return deps

            b_deps = extract_file_deps(base_pf)
            h_deps = extract_file_deps(head_pf)

            for (t_key, ekind), info in b_deps.items():
                if ekind == "IMPORTS" and info["target_path"]:
                    base_dep_pairs.add((rel_path, info["target_path"]))
            for (t_key, ekind), info in h_deps.items():
                if ekind == "IMPORTS" and info["target_path"]:
                    head_dep_pairs.add((rel_path, info["target_path"]))

            for dep_key in sorted(set(b_deps.keys()) | set(h_deps.keys())):
                b_info = b_deps.get(dep_key)
                h_info = h_deps.get(dep_key)
                if b_info is None and h_info is not None:
                    e_status = "added"
                    info = h_info
                elif h_info is None and b_info is not None:
                    e_status = "removed"
                    info = b_info
                else:
                    e_status = "unchanged"
                    info = h_info

                # Keep graph readable: include all added/removed edges + at most 2 unchanged context edges per file
                if e_status == "unchanged" and sum(1 for e in diff_edges.values() if e["source_id"] == file_node_id and e["status"] == "unchanged") >= 2:
                    continue

                tid = info["target_id"]
                if tid not in diff_nodes:
                    diff_nodes[tid] = {
                        "id": tid,
                        "name": info["target_name"],
                        "qualified_name": info["target_path"] or info["target_name"],
                        "file_path": info["target_path"],
                        "kind": info["target_kind"],
                        "language": info["target_lang"],
                        "module": info["target_module"],
                        "status": "unchanged" if info["target_path"] else e_status,
                        "fan_in": 0,
                        "insertions": 0,
                        "deletions": 0,
                        "is_changed_file": False,
                    }

                eid = make_stable_id("diff-edge", file_node_id, tid, info["kind"])
                e_obj = {
                    "id": eid,
                    "source_id": file_node_id,
                    "target_id": tid,
                    "source_name": f_entry["name"],
                    "target_name": info["target_name"],
                    "kind": info["kind"],
                    "status": e_status,
                    "evidence_file": rel_path,
                    "evidence_line": info["line"],
                }
                diff_edges[eid] = e_obj
                if e_status != "unchanged":
                    edge_diffs.append(e_obj)

                    if info["kind"] in {"WRITES", "READS"}:
                        table_diffs.append(
                            {
                                "table": info["target_name"],
                                "operation": info["kind"],
                                "status": e_status,
                                "file_path": rel_path,
                                "line": info["line"],
                            }
                        )

                    # PR Gate Check: New Controller -> DAO/Mapper Layer Violation!
                    if e_status == "added" and info["kind"] == "IMPORTS":
                        sn = f_entry["name"].lower()
                        tn = info["target_name"].lower()
                        if "controller" in sn and (
                            tn.endswith("dao.java") or tn.endswith("mapper.java") or tn.endswith("repository.java")
                        ):
                            new_layer_violations.append(f"{f_entry['name']} 新增直连持久层 {info['target_name']} (L{info['line']})")

        # PR Gate Check: Newly Introduced Bidirectional File Cycle
        for u, v in head_dep_pairs:
            if (v, u) in head_dep_pairs and not ((u, v) in base_dep_pairs and (v, u) in base_dep_pairs):
                if u < v:
                    new_bidirectional_pairs.append(f"{u.rsplit('/', 1)[-1]} ⇄ {v.rsplit('/', 1)[-1]}")

        # PR Gate Check: Write APIs or SQL writes added/modified without any test file change
        added_or_mod_write_ops = [
            td for td in table_diffs if td["operation"] == "WRITES" and td["status"] == "added"
        ]
        added_or_mod_write_apis = [
            ad
            for ad in api_diffs
            if ad["status"] in {"added", "modified"}
            and (ad.get("http_method") or "ANY").upper() in {"POST", "PUT", "DELETE", "PATCH"}
        ]
        if (added_or_mod_write_ops or added_or_mod_write_apis) and not changed_test_files:
            for ad in added_or_mod_write_apis[:4]:
                untouched_write_apis.append(f"{ad.get('http_method') or 'WRITE'} {ad.get('route') or ad['name']} ({ad['file_path']})")
            for td in added_or_mod_write_ops[:4]:
                untouched_write_apis.append(f"新增写表 {td['table']} ({td['file_path']}:{td['line']})")

        # Compose 5-Rule PR Architecture Gate Report
        gate_checks = [
            {
                "id": "no_new_cycle",
                "title": "无新增循环依赖环",
                "status": "block" if new_bidirectional_pairs else "pass",
                "detail": (
                    f"检测到新引入双向依赖：{', '.join(new_bidirectional_pairs[:3])}"
                    if new_bidirectional_pairs
                    else "未检出新增文件级双向耦合环"
                ),
            },
            {
                "id": "no_layer_violation",
                "title": "无新增分层越权直连",
                "status": "block" if new_layer_violations else "pass",
                "detail": (
                    f"控制层新增越权直连：{'; '.join(new_layer_violations[:3])}"
                    if new_layer_violations
                    else "Controller → Service → DAO 分层边界保持整洁"
                ),
            },
            {
                "id": "no_breaking_api",
                "title": "无破坏性接口删除 / 路由变更",
                "status": "warn" if breaking_apis else "pass",
                "detail": (
                    f"发现 {len(breaking_apis)} 处对外接口破坏性变更：{'; '.join(breaking_apis[:2])}"
                    if breaking_apis
                    else "未删除或破坏已有 HTTP 路由契约"
                ),
            },
            {
                "id": "write_path_tested",
                "title": "写接口 / 写表变更同步补齐测试",
                "status": "warn" if untouched_write_apis else "pass",
                "detail": (
                    f"新增/修改了写库路径但本次提交无测试文件变更：{'; '.join(untouched_write_apis[:2])}"
                    if untouched_write_apis
                    else (f"已同步更新 {len(changed_test_files)} 个测试文件" if changed_test_files else "未涉及高危写库逻辑新增")
                ),
            },
            {
                "id": "high_fanin_blast",
                "title": "高扇入核心枢纽变更提醒",
                "status": "warn" if high_fanin_files_touched else "pass",
                "detail": (
                    f"触及 {len(high_fanin_files_touched)} 个高扇入枢纽文件（如 {high_fanin_files_touched[0]['name']} 入度 {high_fanin_files_touched[0]['fan_in']}），建议重点回归"
                    if high_fanin_files_touched
                    else "未触及高扇入核心底座文件"
                ),
            },
        ]

        if any(c["status"] == "block" for c in gate_checks):
            verdict = "BLOCK"
        elif any(c["status"] == "warn" for c in gate_checks):
            verdict = "WARN"
        else:
            verdict = "PASS"

        # Trim diff graph to top 26 highest-signal CONNECTED nodes first (preserving edge endpoints!)
        deg_counter: Counter[str] = Counter()
        for e in diff_edges.values():
            deg_counter[e["source_id"]] += 2 if e["status"] != "unchanged" else 1
            deg_counter[e["target_id"]] += 2 if e["status"] != "unchanged" else 1

        # Prioritize changed files that have actual diff edges so the graph is always rich and connected
        seed_candidates = sorted(
            diff_nodes.values(),
            key=lambda n: (
                0 if deg_counter[n["id"]] > 0 else 1,
                0 if n["is_changed_file"] else 1,
                -deg_counter[n["id"]],
                -(n["fan_in"] * 5 + n["insertions"] + n["deletions"]),
            ),
        )
        kept_ids: set[str] = set()
        for cand in seed_candidates:
            if len(kept_ids) >= 24:
                break
            kept_ids.add(cand["id"])
            # Pull in up to 2 direct diff-edge peers so edges stay intact instead of dangling
            added_peers = 0
            for e in diff_edges.values():
                if len(kept_ids) >= 26 or added_peers >= 2:
                    break
                if e["source_id"] == cand["id"] and e["target_id"] not in kept_ids:
                    kept_ids.add(e["target_id"])
                    added_peers += 1
                elif e["target_id"] == cand["id"] and e["source_id"] not in kept_ids:
                    kept_ids.add(e["source_id"])
                    added_peers += 1

        ranked_nodes = [diff_nodes[nid] for nid in kept_ids if nid in diff_nodes]
        kept_edges = [e for e in diff_edges.values() if e["source_id"] in kept_ids and e["target_id"] in kept_ids]

        return {
            "repo_id": repo_id,
            "repo_name": repo_meta["name"],
            "base": base_info,
            "head": head_info,
            "gate": {
                "verdict": verdict,
                "checks": gate_checks,
            },
            "summary": {
                "total_files_changed": len(all_changed_files_summary),
                "code_files_changed": len(changed_code_files),
                "test_files_changed": len(changed_test_files),
                "insertions": sum(f["insertions"] for f in all_changed_files_summary),
                "deletions": sum(f["deletions"] for f in all_changed_files_summary),
                "symbols_added": sum(1 for s in symbol_diffs if s["status"] == "added"),
                "symbols_modified": sum(1 for s in symbol_diffs if s["status"] == "modified"),
                "symbols_removed": sum(1 for s in symbol_diffs if s["status"] == "removed"),
                "edges_added": sum(1 for e in edge_diffs if e["status"] == "added"),
                "edges_removed": sum(1 for e in edge_diffs if e["status"] == "removed"),
                "api_changes": len(api_diffs),
                "table_changes": len(table_diffs),
            },
            "changed_files": all_changed_files_summary[:100],
            "symbol_diffs": symbol_diffs[:120],
            "api_diffs": api_diffs[:40],
            "table_diffs": table_diffs[:40],
            "edge_diffs": edge_diffs[:80],
            "diff_graph": {
                "nodes": ranked_nodes,
                "edges": kept_edges,
            },
        }

    # ------------------------------------------------------------------
    # 3. Exact Unified File Diff between base_ref and head_ref
    # ------------------------------------------------------------------
    def get_commit_file_diff(
        self,
        repo_id: str,
        base_ref: str,
        head_ref: str,
        rel_path: str,
    ) -> dict[str, Any]:
        repo_meta = self._ensure_git_repo(repo_id)
        root = repo_meta["root_path"]
        norm_path = rel_path.replace("\\", "/").lstrip("/")

        diff_range = [base_ref] if head_ref == "WORKING_TREE" else [base_ref, head_ref]
        rc, out, _ = self._run_git(root, ["diff", "--unified=3", "--no-color", *diff_range, "--", norm_path])

        parsed_lines: list[dict[str, Any]] = []
        old_ln = 0
        new_ln = 0
        hunk_hdr = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")

        if out.strip():
            for raw in out.splitlines()[:450]:
                if raw.startswith(
                    ("diff --git", "index ", "--- ", "+++ ", "new file mode", "deleted file mode", "old mode", "new mode", "similarity index", "rename ")
                ):
                    continue
                if raw.startswith("@@"):
                    m = hunk_hdr.match(raw)
                    if m:
                        old_ln = int(m.group(1))
                        new_ln = int(m.group(2))
                    parsed_lines.append({"type": "hunk", "old_line": None, "new_line": None, "text": raw})
                elif raw.startswith("+"):
                    parsed_lines.append({"type": "add", "old_line": None, "new_line": new_ln, "text": raw[1:]})
                    new_ln += 1
                elif raw.startswith("-"):
                    parsed_lines.append({"type": "del", "old_line": old_ln, "new_line": None, "text": raw[1:]})
                    old_ln += 1
                else:
                    txt = raw[1:] if raw.startswith(" ") else raw
                    parsed_lines.append({"type": "ctx", "old_line": old_ln, "new_line": new_ln, "text": txt})
                    old_ln += 1
                    new_ln += 1
        elif head_ref == "WORKING_TREE":
            # Possibly an untracked brand-new file
            content = self._read_file_at_ref(root, "WORKING_TREE", norm_path)
            if content is not None:
                for idx, ln_txt in enumerate(content.splitlines()[:300], start=1):
                    parsed_lines.append({"type": "add", "old_line": None, "new_line": idx, "text": ln_txt})

        return {
            "path": norm_path,
            "base_ref": base_ref,
            "head_ref": head_ref,
            "language": _detect_language(norm_path) or "text",
            "lines": parsed_lines,
            "additions": sum(1 for l in parsed_lines if l["type"] == "add"),
            "deletions": sum(1 for l in parsed_lines if l["type"] == "del"),
        }

    # ------------------------------------------------------------------
    # 4. Git Evolution Hotspots: Churn x Architectural Fan-in Quadrant
    # ------------------------------------------------------------------
    def get_git_hotspots(
        self,
        repo_id: str,
        days: int = 180,
        max_commits: int = 300,
    ) -> dict[str, Any]:
        repo_meta = self._ensure_git_repo(repo_id)
        root = repo_meta["root_path"]

        rc, log_out, _ = self._run_git(
            root,
            [
                "log",
                f"-n{max_commits}",
                f"--since={days} days ago",
                "--date=short",
                "--numstat",
                "--pretty=format:__H__|%H|%ad|%an",
            ],
        )
        # Fallback without --since if repo commits are older than `days`
        used_window_label = f"近 {days} 天"
        if not log_out.strip():
            rc, log_out, _ = self._run_git(
                root,
                [
                    "log",
                    f"-n{max_commits}",
                    "--date=short",
                    "--numstat",
                    "--pretty=format:__H__|%H|%ad|%an",
                ],
            )
            used_window_label = f"全量历史（最近 {max_commits} 次提交）"

        file_commits: Counter[str] = Counter()
        file_ins: Counter[str] = Counter()
        file_dels: Counter[str] = Counter()
        file_authors: dict[str, set[str]] = defaultdict(set)
        file_last_date: dict[str, str] = {}
        total_commits_scanned = 0

        cur_date = ""
        cur_author = ""
        for raw in log_out.splitlines():
            ln = raw.strip()
            if not ln:
                continue
            if ln.startswith("__H__|"):
                parts = ln.split("|", 3)
                cur_date = parts[2] if len(parts) > 2 else ""
                cur_author = parts[3] if len(parts) > 3 else ""
                total_commits_scanned += 1
                continue
            parts = raw.split("\t")
            if len(parts) == 3:
                ins = int(parts[0]) if parts[0].isdigit() else 0
                dels = int(parts[1]) if parts[1].isdigit() else 0
                rel = parts[2].strip().replace("\\", "/")
                file_commits[rel] += 1
                file_ins[rel] += ins
                file_dels[rel] += dels
                if cur_author:
                    file_authors[rel].add(cur_author)
                if rel not in file_last_date and cur_date:
                    file_last_date[rel] = cur_date

        l2_nodes = self.repo.get_nodes_by_level(repo_id, "L2_FILE")
        items: list[dict[str, Any]] = []
        for f in l2_nodes:
            if f.get("is_test") or not f.get("file_path"):
                continue
            fp = f["file_path"]
            churn = file_commits.get(fp, 0)
            fan_in = int(f.get("metadata", {}).get("in_degree", 0))
            fan_out = int(f.get("metadata", {}).get("out_degree", 0))
            loc = int(f.get("loc", 0))
            if churn == 0 and fan_in < 3:
                continue

            # CodeScene-inspired composite risk score: churn * log(1 + fan_in) * log(1 + loc/20)
            risk_score = round(
                (churn + 0.5) * (1.0 + math.log1p(fan_in) * 1.45) * (0.8 + math.log1p(loc / 30.0) * 0.55),
                1,
            )
            items.append(
                {
                    "node_id": f["id"],
                    "name": f["name"],
                    "file_path": fp,
                    "module": str(f.get("metadata", {}).get("module_name") or ""),
                    "language": f.get("language") or "",
                    "churn_commits": churn,
                    "lines_added": file_ins.get(fp, 0),
                    "lines_deleted": file_dels.get(fp, 0),
                    "authors_count": len(file_authors.get(fp, set())),
                    "last_modified": file_last_date.get(fp, "-"),
                    "fan_in": fan_in,
                    "fan_out": fan_out,
                    "loc": loc,
                    "hotspot_score": risk_score,
                }
            )

        items.sort(key=lambda x: (x["hotspot_score"], x["churn_commits"], x["fan_in"]), reverse=True)
        top_items = items[:80]

        max_churn = max((x["churn_commits"] for x in top_items), default=1)
        max_fan_in = max((x["fan_in"] for x in top_items), default=1)
        churn_mid = max(2, round(max_churn * 0.35))
        fanin_mid = max(3, round(max_fan_in * 0.3))

        for x in top_items:
            high_c = x["churn_commits"] >= churn_mid
            high_f = x["fan_in"] >= fanin_mid
            if high_c and high_f:
                x["quadrant"] = "critical_hotspot"
            elif high_c:
                x["quadrant"] = "active_feature"
            elif high_f:
                x["quadrant"] = "stable_core"
            else:
                x["quadrant"] = "quiet"

        return {
            "repo_id": repo_id,
            "repo_name": repo_meta["name"],
            "window_label": used_window_label,
            "commits_scanned": total_commits_scanned,
            "thresholds": {"churn": churn_mid, "fan_in": fanin_mid},
            "quadrant_counts": {
                "critical_hotspot": sum(1 for x in top_items if x["quadrant"] == "critical_hotspot"),
                "active_feature": sum(1 for x in top_items if x["quadrant"] == "active_feature"),
                "stable_core": sum(1 for x in top_items if x["quadrant"] == "stable_core"),
                "quiet": sum(1 for x in top_items if x["quadrant"] == "quiet"),
            },
            "items": top_items,
        }
