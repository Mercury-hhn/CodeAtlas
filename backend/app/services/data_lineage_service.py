from __future__ import annotations

import os
import re
from collections import Counter, defaultdict, deque
from pathlib import Path
from typing import Any

from app.db.repository import AtlasRepository
from app.parser.base import make_stable_id
from app.parser.scanner import DEFAULT_EXCLUDED_DIRS
from app.services.graph_service import GraphService

STATE_FIELD_SETTER_RE = re.compile(
    r"\.set([A-Z][A-Za-z0-9]*(?:Status|State|Phase|Stage|Result|Flag|Role))\s*\(([^)]{1,80})\)"
)
SQL_STATE_SET_RE = re.compile(
    r"\bSET\b[^;]{0,200}\b([a-z][a-z0-9_]*(?:status|state|phase|stage|flag))\s*=\s*([^\s,;\)]{1,40})",
    re.I,
)
SQL_STATE_WHERE_RE = re.compile(
    r"\bWHERE\b[^;]{0,240}\b([a-z][a-z0-9_]*(?:status|state|phase|stage|flag))\s*(?:=|IN|!=|<>)\s*([^\s,;\)]{1,40})",
    re.I,
)
FRONT_STATE_BRANCH_RE = re.compile(
    r"(?:===|!==|==|!=)\s*['\"]([A-Za-z0-9_\u4e00-\u9fa5-]{2,24})['\"]"
)
STATE_FIELD_MENTION_RE = re.compile(
    r"\b([a-z][a-zA-Z0-9_]*(?:Status|State|status|state))\b"
)


def _canonical_field_name(raw: str) -> str:
    # Normalize camelCase `orderStatus` -> snake_case `order_status`
    s1 = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", raw.strip()).lower()
    return s1.lstrip("_")


def _clean_state_value(raw: str) -> str:
    val = raw.strip().strip("\"'`")
    val = re.sub(r"^#\s*\{[^}]+\}$", "dynamic_param", val)
    if val.startswith("#{") or val.startswith("${") or val == "?":
        return "动态参数"
    if "." in val and len(val) < 42:
        # e.g., Order.ORDERSTATUS_YES or SubmissionStatus.GRADED
        val = val.rsplit(".", 1)[-1]
    val = re.sub(r"\s+", " ", val)
    return val[:28] if val else "动态值"


class DataLineageService:
    """
    Data-Centric Table & Redis Lineage Engine (V0.3).
    Centers any discovered SQL Table or Redis/Lua Lock and traces:
      - LEFT  : Writers (DAO/Service WRITES) + Upstream HTTP Endpoints triggering those writes
      - CENTER: Selected Table / Redis Lock
      - RIGHT : Readers (DAO/Service READS) + Upstream HTTP Endpoints reading it
    """

    def __init__(self, repo: AtlasRepository, graph_service: GraphService) -> None:
        self.repo = repo
        self.graph_service = graph_service
        self._state_cache: dict[tuple[str, str], dict[str, Any]] = {}

    def list_data_assets(self, repo_id: str) -> dict[str, Any]:
        repo_meta = self.repo.get_repo(repo_id)
        if not repo_meta:
            raise KeyError(f"Repository not found: {repo_id}")

        g = self.graph_service.get_nx_graph(repo_id)
        l3_nodes = self.repo.get_nodes_by_level(repo_id, "L3_SYMBOL")
        assets: list[dict[str, Any]] = []

        for n in l3_nodes:
            if n["kind"] not in {"table", "cache"}:
                continue
            writers = 0
            readers = 0
            if n["id"] in g:
                for pred in g.predecessors(n["id"]):
                    ed = g.edges[pred, n["id"]]
                    if ed.get("kind") == "WRITES":
                        writers += 1
                    elif ed.get("kind") == "READS":
                        readers += 1
            assets.append(
                {
                    "id": n["id"],
                    "name": n["name"],
                    "kind": n["kind"],  # table | cache
                    "language": n.get("language"),
                    "file_path": n.get("file_path"),
                    "writers_count": writers,
                    "readers_count": readers,
                    "total_touchpoints": writers + readers,
                }
            )

        assets.sort(key=lambda a: (a["total_touchpoints"], a["writers_count"], a["name"]), reverse=True)
        return {
            "repo_id": repo_id,
            "total": len(assets),
            "tables_count": sum(1 for a in assets if a["kind"] == "table"),
            "caches_count": sum(1 for a in assets if a["kind"] == "cache"),
            "assets": assets,
        }

    def get_table_lineage(self, repo_id: str, table_id: str | None = None) -> dict[str, Any]:
        assets_info = self.list_data_assets(repo_id)
        assets = assets_info["assets"]
        if not assets:
            return {
                "center": None,
                "nodes": [],
                "edges": [],
                "writers": [],
                "readers": [],
                "upstream_endpoints": [],
            }

        target_id = table_id or assets[0]["id"]
        center = self.repo.get_node(repo_id, target_id)
        if not center:
            raise KeyError(f"Data asset not found: {target_id}")

        g = self.graph_service.get_nx_graph(repo_id)
        node_ids: set[str] = {center["id"]}
        role_map: dict[str, str] = {center["id"]: "center"}
        lineage_edges: dict[str, dict[str, Any]] = {}

        writer_ids: list[str] = []
        reader_ids: list[str] = []

        if center["id"] in g:
            for pred in g.predecessors(center["id"]):
                ed = g.edges[pred, center["id"]]
                if ed.get("level") != "L3_SYMBOL" or ed.get("confidence") == "heuristic":
                    continue
                if g.nodes[pred].get("is_test"):
                    continue
                if ed.get("kind") == "WRITES" and len(writer_ids) < 8:
                    writer_ids.append(pred)
                    node_ids.add(pred)
                    role_map[pred] = "writer"
                    lineage_edges[ed["id"]] = self._edge_dict(repo_id, pred, center["id"], ed)
                elif ed.get("kind") == "READS" and len(reader_ids) < 8:
                    reader_ids.append(pred)
                    node_ids.add(pred)
                    if pred not in role_map:
                        role_map[pred] = "reader"
                    lineage_edges[ed["id"]] = self._edge_dict(repo_id, pred, center["id"], ed)

        # Trace up to 2 hops upstream from writers & readers to surface triggering HTTP endpoints / Services
        def trace_upstream(seeds: list[str], upstream_role: str, cap: int = 6) -> None:
            added = 0
            q: deque[tuple[str, int]] = deque((s, 0) for s in seeds)
            visited = set(seeds)
            while q and added < cap:
                curr, dist = q.popleft()
                if dist >= 2 or curr not in g:
                    continue
                preds = [
                    (p, g.edges[p, curr])
                    for p in g.predecessors(curr)
                    if g.edges[p, curr].get("level") == "L3_SYMBOL"
                    and g.edges[p, curr].get("confidence") != "heuristic"
                    and not g.nodes[p].get("is_test")
                    and p != center["id"]
                ]
                # Prefer HTTP endpoints first!
                preds.sort(key=lambda item: (0 if g.nodes[item[0]].get("kind") == "endpoint" else 1))
                for p, ed in preds:
                    if p not in visited:
                        visited.add(p)
                        if p not in node_ids:
                            node_ids.add(p)
                            role_map[p] = upstream_role
                            added += 1
                        lineage_edges[ed["id"]] = self._edge_dict(repo_id, p, curr, ed)
                        if added >= cap:
                            break
                        q.append((p, dist + 1))

        trace_upstream(writer_ids, "write_entry", cap=6)
        trace_upstream(reader_ids, "read_entry", cap=6)

        all_nodes = self.repo.get_nodes_by_ids(repo_id, node_ids)
        for n in all_nodes:
            n["metadata"] = {
                **n.get("metadata", {}),
                "lineage_role": role_map.get(n["id"], "reader"),
            }

        writers = [n for n in all_nodes if role_map.get(n["id"]) in {"writer", "write_entry"}]
        readers = [n for n in all_nodes if role_map.get(n["id"]) in {"reader", "read_entry"}]
        endpoints = [n for n in all_nodes if n["kind"] == "endpoint"]

        return {
            "center": next((n for n in all_nodes if n["id"] == center["id"]), center),
            "nodes": all_nodes,
            "edges": list(lineage_edges.values()),
            "writers": writers,
            "readers": readers,
            "upstream_endpoints": endpoints,
        }

    @staticmethod
    def _edge_dict(repo_id: str, u: str, v: str, ed: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": ed["id"],
            "repo_id": repo_id,
            "level": ed.get("level", "L3_SYMBOL"),
            "source_id": u,
            "target_id": v,
            "kind": ed.get("kind", "CALLS"),
            "confidence": ed.get("confidence", "exact"),
            "weight": ed.get("weight", 1),
            "evidence_file": ed.get("evidence_file"),
            "evidence_line": ed.get("evidence_line"),
        }

    # ------------------------------------------------------------------
    # V1.0 Column / State-Machine Flow Lineage (状态机字段流转图)
    # ------------------------------------------------------------------
    def list_state_fields(self, repo_id: str) -> dict[str, Any]:
        repo_meta = self.repo.get_repo(repo_id)
        if not repo_meta:
            raise KeyError(f"Repository not found: {repo_id}")
        cache_key = (repo_id, str(repo_meta.get("updated_at") or ""))
        cached = self._state_cache.get(cache_key)
        if cached is not None:
            return cached

        root = Path(repo_meta["root_path"])
        l2_nodes = self.repo.get_nodes_by_level(repo_id, "L2_FILE")
        scanned_rel_paths: set[str] = set()

        field_writers: dict[str, list[dict[str, Any]]] = defaultdict(list)
        field_readers: dict[str, list[dict[str, Any]]] = defaultdict(list)
        field_values: dict[str, Counter[str]] = defaultdict(Counter)

        for f in l2_nodes:
            if f.get("is_test") or not f.get("file_path"):
                continue
            fp = f["file_path"]
            scanned_rel_paths.add(fp)
            full = root / fp
            if not full.is_file():
                continue
            try:
                text = full.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if not any(k in text.lower() for k in ("status", "state", "phase")):
                continue

            lang = f.get("language") or ""
            lines = text.splitlines()
            for idx, ln in enumerate(lines, start=1):
                if len(ln) > 360:
                    continue
                low = ln.lower()
                if "status" not in low and "state" not in low and "phase" not in low:
                    continue

                # Java setter writes: order.setOrderStatus(Order.ORDERSTATUS_YES)
                for m in STATE_FIELD_SETTER_RE.finditer(ln):
                    cname = _canonical_field_name(m.group(1))
                    val = _clean_state_value(m.group(2))
                    field_values[cname][val] += 1
                    if len(field_writers[cname]) < 24:
                        field_writers[cname].append(
                            {
                                "node_id": f["id"],
                                "file_path": fp,
                                "file_name": f["name"],
                                "language": lang,
                                "line": idx,
                                "value": val,
                                "snippet": ln.strip()[:90],
                            }
                        )

                # SQL UPDATE ... SET xxx_status = ...
                for m in SQL_STATE_SET_RE.finditer(ln):
                    cname = _canonical_field_name(m.group(1))
                    val = _clean_state_value(m.group(2))
                    field_values[cname][val] += 1
                    if len(field_writers[cname]) < 24:
                        field_writers[cname].append(
                            {
                                "node_id": f["id"],
                                "file_path": fp,
                                "file_name": f["name"],
                                "language": lang or "sql",
                                "line": idx,
                                "value": val,
                                "snippet": ln.strip()[:90],
                            }
                        )

                # SQL WHERE xxx_status = ...
                for m in SQL_STATE_WHERE_RE.finditer(ln):
                    cname = _canonical_field_name(m.group(1))
                    val = _clean_state_value(m.group(2))
                    field_values[cname][val] += 1
                    if len(field_readers[cname]) < 24:
                        field_readers[cname].append(
                            {
                                "node_id": f["id"],
                                "file_path": fp,
                                "file_name": f["name"],
                                "language": lang or "sql",
                                "line": idx,
                                "value": val,
                                "snippet": ln.strip()[:90],
                            }
                        )

                # Frontend / Backend branch checks: if (order.orderStatus === '已到诊')
                if lang in {"vue", "typescript", "javascript", "java", "python"} and ("==" in ln or ".equals(" in ln):
                    fms = STATE_FIELD_MENTION_RE.findall(ln)
                    if fms:
                        cname = _canonical_field_name(fms[0])
                        bm = FRONT_STATE_BRANCH_RE.search(ln)
                        val = bm.group(1) if bm else "条件分支"
                        field_values[cname][val] += 1
                        if len(field_readers[cname]) < 24:
                            field_readers[cname].append(
                                {
                                    "node_id": f["id"],
                                    "file_path": fp,
                                    "file_name": f["name"],
                                    "language": lang,
                                    "line": idx,
                                    "value": val,
                                    "snippet": ln.strip()[:90],
                                }
                            )

        # Also scan MyBatis XML files under root while pruning build/vendor dirs
        xml_candidates: list[Path] = []
        if root.is_dir():
            for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
                dirnames[:] = [
                    d for d in dirnames
                    if d not in DEFAULT_EXCLUDED_DIRS and not d.startswith(".tmp_")
                ]
                for fname in filenames:
                    low_name = fname.lower()
                    if low_name.endswith("dao.xml") or low_name.endswith("mapper.xml"):
                        xml_candidates.append(Path(dirpath) / fname)
                        if len(xml_candidates) >= 80:
                            break
                if len(xml_candidates) >= 80:
                    break

        for xml_file in xml_candidates:
            try:
                rel = xml_file.relative_to(root).as_posix()
                if rel in scanned_rel_paths:
                    continue
                lines = xml_file.read_text(encoding="utf-8", errors="ignore").splitlines()
            except Exception:
                continue
            for idx, ln in enumerate(lines, start=1):
                if "status" not in ln.lower() and "state" not in ln.lower():
                    continue
                for m in SQL_STATE_SET_RE.finditer(ln):
                    cname = _canonical_field_name(m.group(1))
                    val = _clean_state_value(m.group(2))
                    field_values[cname][val] += 1
                    field_writers[cname].append(
                        {"node_id": make_stable_id(repo_id, "xml", rel), "file_path": rel, "file_name": xml_file.name, "language": "sql", "line": idx, "value": val, "snippet": ln.strip()[:90]}
                    )
                for m in SQL_STATE_WHERE_RE.finditer(ln):
                    cname = _canonical_field_name(m.group(1))
                    val = _clean_state_value(m.group(2))
                    field_values[cname][val] += 1
                    field_readers[cname].append(
                        {"node_id": make_stable_id(repo_id, "xml", rel), "file_path": rel, "file_name": xml_file.name, "language": "sql", "line": idx, "value": val, "snippet": ln.strip()[:90]}
                    )

        fields_summary: list[dict[str, Any]] = []
        all_names = set(field_writers.keys()) | set(field_readers.keys())
        for cname in all_names:
            w_list = field_writers.get(cname, [])
            r_list = field_readers.get(cname, [])
            if len(w_list) + len(r_list) < 2:
                continue
            # Filter noisy generic words like http_status
            if cname in {"http_status", "response_status", "status_code"}:
                continue
            vals = [v for v, _ in field_values[cname].most_common(8)]
            fields_summary.append(
                {
                    "field": cname,
                    "writers_count": len(w_list),
                    "readers_count": len(r_list),
                    "states": vals,
                    "writers": w_list[:14],
                    "readers": r_list[:14],
                }
            )

        fields_summary.sort(
            key=lambda x: (x["writers_count"] > 0, x["writers_count"] + x["readers_count"]),
            reverse=True,
        )
        result = {
            "repo_id": repo_id,
            "total": len(fields_summary),
            "fields": fields_summary[:25],
        }
        self._state_cache[cache_key] = result
        return result

    def get_state_machine_lineage(self, repo_id: str, field: str | None = None) -> dict[str, Any]:
        info = self.list_state_fields(repo_id)
        fields = info["fields"]
        if not fields:
            return {"field": None, "states": [], "nodes": [], "edges": [], "writers": [], "readers": []}

        chosen = next((f for f in fields if field and f["field"] == field), fields[0])
        cname = chosen["field"]

        # Build 3-column state machine graph: Writers -> State Values (center) -> Readers / Frontend Branches
        nodes: list[dict[str, Any]] = []
        edges: list[dict[str, Any]] = []
        seen_nodes: set[str] = set()

        def ensure_state_node(val: str) -> str:
            sid = make_stable_id(repo_id, "state-val", cname, val)
            if sid not in seen_nodes:
                seen_nodes.add(sid)
                nodes.append(
                    {
                        "id": sid,
                        "level": "L3_SYMBOL",
                        "kind": "table",
                        "name": f"{cname} = {val}",
                        "qualified_name": f"state::{cname}::{val}",
                        "parent_id": None,
                        "file_path": None,
                        "language": "state",
                        "start_line": None,
                        "end_line": None,
                        "loc": 0,
                        "is_test": False,
                        "metadata": {"lineage_role": "center", "state_value": val},
                    }
                )
            return sid

        seen_w_files: set[tuple[str, str]] = set()
        for w in chosen["writers"][:10]:
            wkey = (w["file_path"], w["value"])
            if wkey in seen_w_files:
                continue
            seen_w_files.add(wkey)
            wid = make_stable_id(repo_id, "sm-writer", w["file_path"], str(w["line"]))
            if wid not in seen_nodes:
                seen_nodes.add(wid)
                nodes.append(
                    {
                        "id": wid,
                        "level": "L3_SYMBOL",
                        "kind": "method",
                        "name": f"{w['file_name']}:{w['line']}",
                        "qualified_name": w["snippet"],
                        "parent_id": None,
                        "file_path": w["file_path"],
                        "language": w["language"],
                        "start_line": w["line"],
                        "end_line": w["line"],
                        "loc": 1,
                        "is_test": False,
                        "metadata": {"lineage_role": "writer", "snippet": w["snippet"]},
                    }
                )
            sid = ensure_state_node(w["value"])
            edges.append(
                {
                    "id": make_stable_id("sm-e", wid, sid),
                    "level": "L3_SYMBOL",
                    "source_id": wid,
                    "target_id": sid,
                    "kind": "WRITES",
                    "confidence": "exact",
                    "weight": 1,
                    "evidence_file": w["file_path"],
                    "evidence_line": w["line"],
                }
            )

        seen_r_files: set[tuple[str, str]] = set()
        for r in chosen["readers"][:10]:
            rkey = (r["file_path"], r["value"])
            if rkey in seen_r_files:
                continue
            seen_r_files.add(rkey)
            rid = make_stable_id(repo_id, "sm-reader", r["file_path"], str(r["line"]))
            if rid not in seen_nodes:
                seen_nodes.add(rid)
                nodes.append(
                    {
                        "id": rid,
                        "level": "L3_SYMBOL",
                        "kind": "endpoint" if r["language"] in {"vue", "typescript", "javascript"} else "method",
                        "name": f"{r['file_name']}:{r['line']}",
                        "qualified_name": r["snippet"],
                        "parent_id": None,
                        "file_path": r["file_path"],
                        "language": r["language"],
                        "start_line": r["line"],
                        "end_line": r["line"],
                        "loc": 1,
                        "is_test": False,
                        "metadata": {"lineage_role": "reader", "snippet": r["snippet"]},
                    }
                )
            sid = ensure_state_node(r["value"])
            edges.append(
                {
                    "id": make_stable_id("sm-e", sid, rid),
                    "level": "L3_SYMBOL",
                    "source_id": sid,
                    "target_id": rid,
                    "kind": "READS",
                    "confidence": "exact",
                    "weight": 1,
                    "evidence_file": r["file_path"],
                    "evidence_line": r["line"],
                }
            )

        return {
            "field": cname,
            "states": chosen["states"],
            "nodes": nodes,
            "edges": edges,
            "writers": chosen["writers"],
            "readers": chosen["readers"],
        }
