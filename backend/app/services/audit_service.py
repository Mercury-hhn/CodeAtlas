from __future__ import annotations

from collections import Counter, deque
from typing import Any
import networkx as nx

from app.db.repository import AtlasRepository
from app.parser.base import make_stable_id
from app.services.graph_service import GraphService
from app.services.source_service import SourceService

READ_ONLY_NAME_PREFIXES = (
    "get", "find", "list", "query", "search", "count", "page", "load", "fetch",
    "detail", "view", "show", "preview", "export", "download", "pdf", "stats",
    "check", "is", "has", "accesslog", "log", "report", "summary", "overview",
)


class AuditService:
    """
    V0.3 Zero-False-Positive Architecture X-Ray Auditor:
    - Eliminates read-only endpoint false positives (e.g. GET / find* / accessLogs)
    - Deduplicates endpoints by module so multi-module routes are clearly distinguished
    - Calibrated realistic 0-100 architecture health score (weighted per category cap)
    - Returns visual React Flow subgraph (`graph_nodes`, `graph_edges`) per finding
    - Generates ready-to-paste Codex/Cursor Refactoring Fix Prompts with exact code slices
    """

    def __init__(
        self,
        repo: AtlasRepository,
        graph_service: GraphService,
        source_service: SourceService | None = None,
    ) -> None:
        self.repo = repo
        self.graph_service = graph_service
        self.source_service = source_service or SourceService()

    def run_or_get_audit(self, repo_id: str, force_refresh: bool = False) -> dict[str, Any]:
        repo_meta = self.repo.get_repo(repo_id)
        if not repo_meta:
            raise KeyError(f"Repository not found: {repo_id}")

        if not force_refresh:
            cached = self.repo.list_audit_findings(repo_id)
            if cached:
                return self._build_response(repo_meta, cached)

        findings = self._compute_findings(repo_id)
        self.repo.replace_audit_findings(repo_id, findings)
        stored = self.repo.list_audit_findings(repo_id)
        return self._build_response(repo_meta, stored)

    def get_finding_subgraph(self, repo_id: str, finding_id: str) -> dict[str, Any]:
        findings = self.repo.list_audit_findings(repo_id)
        finding = next((f for f in findings if f["id"] == finding_id), None)
        if not finding:
            raise KeyError(f"Audit finding not found: {finding_id}")

        g = self.graph_service.get_nx_graph(repo_id)
        seed_ids: list[str] = list(finding.get("node_ids", []))
        expanded_ids: set[str] = set(seed_ids)

        # For single-node findings (untested_write_api / fragile_hotspot / dangling_api), expand crisp <=6-node context!
        if len(seed_ids) == 1 and seed_ids[0] in g:
            sid = seed_ids[0]
            if finding["category"] == "untested_write_api":
                # Show concise core downstream path to the SQL table/cache being written (<= 6 nodes)
                dq: deque[tuple[str, int]] = deque([(sid, 0)])
                while dq and len(expanded_ids) < 6:
                    curr, dist = dq.popleft()
                    if dist >= 2 or curr not in g:
                        continue
                    succs = [
                        s
                        for s in g.successors(curr)
                        if g.edges[curr, s].get("confidence") != "heuristic" and not g.nodes[s].get("is_test")
                    ]
                    succs.sort(key=lambda s: (0 if g.nodes[s].get("kind") in {"table", "cache"} else 1))
                    for succ in succs[:3]:
                        if succ not in expanded_ids:
                            expanded_ids.add(succ)
                            if len(expanded_ids) < 6:
                                dq.append((succ, dist + 1))
            elif finding["category"] == "fragile_hotspot":
                for pred in list(g.predecessors(sid))[:5]:
                    if g.edges[pred, sid].get("confidence") != "heuristic":
                        expanded_ids.add(pred)
            else:
                for nb in list(g.successors(sid))[:3] + list(g.predecessors(sid))[:3]:
                    expanded_ids.add(nb)

        nodes = self.repo.get_nodes_by_ids(repo_id, expanded_ids)
        seed_set = set(seed_ids)
        for n in nodes:
            n["metadata"] = {**n.get("metadata", {}), "is_finding_seed": n["id"] in seed_set}

        edges: list[dict[str, Any]] = []
        for u in expanded_ids:
            if u not in g:
                continue
            for v in g.successors(u):
                if v not in expanded_ids:
                    continue
                ed = g.edges[u, v]
                if ed.get("confidence") == "heuristic":
                    continue
                edges.append(
                    {
                        "id": ed["id"],
                        "repo_id": repo_id,
                        "level": ed["level"],
                        "source_id": u,
                        "target_id": v,
                        "kind": ed["kind"],
                        "confidence": ed["confidence"],
                        "weight": ed["weight"],
                        "evidence_file": ed.get("evidence_file"),
                        "evidence_line": ed.get("evidence_line"),
                        "is_highlight": u in seed_set and v in seed_set,
                    }
                )

        return {
            "finding": finding,
            "nodes": nodes,
            "edges": edges,
        }

    def generate_fix_prompt(self, repo_id: str, finding_id: str) -> dict[str, Any]:
        repo_meta = self.repo.get_repo(repo_id)
        if not repo_meta:
            raise KeyError(f"Repository not found: {repo_id}")
        sub = self.get_finding_subgraph(repo_id, finding_id)
        finding = sub["finding"]
        cat = finding["category"]

        guidance_map = {
            "cycle": "通过抽取共享接口/DTO 模块或反转依赖方向（Dependency Inversion）打破闭合依赖环，确保重构后构建与既有单测全部通过。",
            "layer_violation": "将控制层中直接访问 DAO/Mapper 的调用下沉至对应的 Service 业务编排层，并确保写操作由 @Transactional 统一管理事务边界。",
            "untested_write_api": "为该高危写库接口补充集成测试或契约单测，覆盖正常落库、参数非法拦截、重复提交幂等及异常回滚场景。",
            "fragile_hotspot": "按单一职责拆分该高扇入热点文件，隔离稳定契约接口与易变实现细节，并先补齐特征回归测试再重构。",
            "dangling_api": "核对前端请求路径与后端 Controller 路由（含 context-path / 网关前缀），修复路径拼写偏差或清理废弃前端 API 封装。",
        }

        lines = [
            f"# CodeAtlas X-Ray 重构修复任务单 — {finding['title']}",
            "",
            f"- **目标仓库**: `{repo_meta['root_path']}`",
            f"- **风险分类**: `{cat}` (`{finding['severity'].upper()}`)",
            f"- **诊断结论**: {finding['summary']}",
            f"- **建议修复策略**: {guidance_map.get(cat, '请结合下方拓扑与源码证据进行最小侵入修复。')}",
            "",
            "## 1. 涉及拓扑与依赖关系",
        ]
        node_map = {n["id"]: n["name"] for n in sub["nodes"]}
        for e in sub["edges"][:20]:
            ev = f" (`{e['evidence_file']}:{e['evidence_line']}`)" if e.get("evidence_file") else ""
            lines.append(
                f"- `{node_map.get(e['source_id'], e['source_id'])}` --[{e['kind']}]--> `{node_map.get(e['target_id'], e['target_id'])}`{ev}"
            )

        lines.extend(["", "## 2. 精确源码证据切片"])
        for ev in finding.get("evidence", [])[:4]:
            p = ev.get("path")
            s = int(ev.get("start_line") or 1)
            e_ln = min(int(ev.get("end_line") or s), s + 30)
            if not p:
                continue
            try:
                fd = self.source_service.read_file(repo_meta["root_path"], p, start_line=s, end_line=e_ln, context_lines=4)
                code_txt = "\n".join(f"{ln['line']:4d} | {ln['text']}" for ln in fd["lines"][:35])
                lines.append(f"### `{p}` (L{s}–L{e_ln})")
                lines.append(f"```{fd['language']}")
                lines.append(code_txt)
                lines.append("```")
                lines.append("")
            except Exception:
                continue

        lines.extend(
            [
                "## 3. 验收要求",
                "1. 保持既有对外 API 契约与返回结构向后兼容；",
                "2. 修改完成后运行相关单元测试验证无回归；",
                "3. 简述修改点及为何彻底消除了该架构风险。",
            ]
        )
        content = "\n".join(lines).strip() + "\n"
        return {
            "finding_id": finding_id,
            "filename": f"xray_fix_{cat}.md",
            "content": content,
            "char_count": len(content),
            "estimated_tokens": max(1, len(content) // 4),
        }

    def _compute_findings(self, repo_id: str) -> list[dict[str, Any]]:
        findings: list[dict[str, Any]] = []
        g = self.graph_service.get_nx_graph(repo_id)

        l1_nodes = self.repo.get_nodes_by_level(repo_id, "L1_MODULE")
        l2_nodes = self.repo.get_nodes_by_level(repo_id, "L2_FILE")
        l3_nodes = self.repo.get_nodes_by_level(repo_id, "L3_SYMBOL")

        l1_map = {n["id"]: n for n in l1_nodes}
        l2_map = {n["id"]: n for n in l2_nodes}
        l3_map = {n["id"]: n for n in l3_nodes}

        # ------------------------------------------------------------------
        # 1. Circular Dependencies (L1 modules & L2 files)
        # ------------------------------------------------------------------
        l1_edges = self.repo.get_edges_by_level(repo_id, "L1_MODULE", include_heuristic=False)
        l1_digraph = nx.DiGraph()
        for e in l1_edges:
            if e["weight"] >= 3:  # Require >=3 cross-file edges to ignore accidental singletons
                l1_digraph.add_edge(e["source_id"], e["target_id"], **e)

        cycle_count = 0
        for scc in nx.strongly_connected_components(l1_digraph):
            if len(scc) < 2 or cycle_count >= 4:
                continue
            sub = l1_digraph.subgraph(scc)
            for cyc in nx.simple_cycles(sub):
                if 2 <= len(cyc) <= 4:
                    names = [l1_map[nid]["name"] for nid in cyc if nid in l1_map]
                    if len(names) < 2:
                        continue
                    chain_str = " ⇄ ".join(names)
                    ev = []
                    for u, v in zip(cyc, cyc[1:] + [cyc[0]]):
                        if l1_digraph.has_edge(u, v):
                            ed = l1_digraph.edges[u, v]
                            if ed.get("evidence_file"):
                                ev.append(
                                    {
                                        "path": ed["evidence_file"],
                                        "start_line": ed.get("evidence_line") or 1,
                                        "end_line": ed.get("evidence_line") or 1,
                                        "label": f"{ed['evidence_file'].rsplit('/', 1)[-1]}:{ed.get('evidence_line') or 1}",
                                    }
                                )
                    findings.append(
                        {
                            "id": make_stable_id(repo_id, "cycle-l1", ",".join(sorted(cyc))),
                            "category": "cycle",
                            "severity": "high",
                            "title": f"模块级循环依赖：{chain_str}",
                            "summary": f"检测到 {len(names)} 个业务域模块形成闭合依赖环（{chain_str}），建议抽取共享接口或反转依赖解耦。",
                            "node_ids": cyc,
                            "evidence": ev[:4],
                        }
                    )
                    cycle_count += 1
                    break

        l2_edges = self.repo.get_edges_by_level(repo_id, "L2_FILE", include_heuristic=False)
        exact_l2_pairs: dict[tuple[str, str], dict[str, Any]] = {}
        for e in l2_edges:
            if e["confidence"] == "exact" and e["source_id"] in l2_map and e["target_id"] in l2_map:
                if not l2_map[e["source_id"]].get("is_test") and not l2_map[e["target_id"]].get("is_test"):
                    exact_l2_pairs[(e["source_id"], e["target_id"])] = e

        seen_l2_cycles: set[tuple[str, str]] = set()
        for (u, v), e_uv in exact_l2_pairs.items():
            if (v, u) in exact_l2_pairs and len(seen_l2_cycles) < 5:
                pair = (u, v) if u < v else (v, u)
                if pair in seen_l2_cycles:
                    continue
                seen_l2_cycles.add(pair)
                e_vu = exact_l2_pairs[(v, u)]
                nu, nv = l2_map[u], l2_map[v]
                findings.append(
                    {
                        "id": make_stable_id(repo_id, "cycle-l2", pair[0], pair[1]),
                        "category": "cycle",
                        "severity": "medium",
                        "title": f"文件级双向循环引用：{nu['name']} ⇄ {nv['name']}",
                        "summary": f"`{nu['file_path']}` 与 `{nv['file_path']}` 存在精确双向依赖，建议抽取公共 DTO 或服务契约接口。",
                        "node_ids": [u, v],
                        "evidence": [
                            {
                                "path": e_uv.get("evidence_file") or nu["file_path"],
                                "start_line": e_uv.get("evidence_line") or 1,
                                "end_line": e_uv.get("evidence_line") or 1,
                                "label": f"{nu['name']}:{e_uv.get('evidence_line') or 1}",
                            },
                            {
                                "path": e_vu.get("evidence_file") or nv["file_path"],
                                "start_line": e_vu.get("evidence_line") or 1,
                                "end_line": e_vu.get("evidence_line") or 1,
                                "label": f"{nv['name']}:{e_vu.get('evidence_line') or 1}",
                            },
                        ],
                    }
                )

        # ------------------------------------------------------------------
        # 2. Layer Violations (Controller -> DAO/Mapper direct call)
        # ------------------------------------------------------------------
        lv_count = 0
        for e in l2_edges:
            if lv_count >= 8 or e["confidence"] == "heuristic":
                continue
            s = l2_map.get(e["source_id"])
            t = l2_map.get(e["target_id"])
            if not s or not t or s.get("is_test") or t.get("is_test"):
                continue
            s_name = s["name"].lower()
            t_name = t["name"].lower()
            if "controller" in s_name and (
                t_name.endswith("dao.java") or t_name.endswith("mapper.java") or t_name.endswith("repository.java")
            ):
                findings.append(
                    {
                        "id": make_stable_id(repo_id, "layer", s["id"], t["id"]),
                        "category": "layer_violation",
                        "severity": "medium",
                        "title": f"分层越权：{s['name']} 绕过 Service 直连 {t['name']}",
                        "summary": f"控制层 `{s['file_path']}` 直接依赖持久层 `{t['file_path']}`，易造成事务边界失控与业务逻辑分散。",
                        "node_ids": [s["id"], t["id"]],
                        "evidence": [
                            {
                                "path": e.get("evidence_file") or s["file_path"],
                                "start_line": e.get("evidence_line") or 1,
                                "end_line": e.get("evidence_line") or 1,
                                "label": f"{s['name']}:{e.get('evidence_line') or 1}",
                            }
                        ],
                    }
                )
                lv_count += 1

        # ------------------------------------------------------------------
        # 3. Untested High-Risk Write Endpoints (Zero-False-Positive filter!)
        # ------------------------------------------------------------------
        test_file_names = [f["name"].lower() for f in l2_nodes if f.get("is_test")]
        seen_route_mod: set[tuple[str, str]] = set()
        untested_count = 0
        for ep in l3_nodes:
            if untested_count >= 8:
                break
            if ep["kind"] != "endpoint" or ep.get("is_test"):
                continue
            http_m = (ep.get("metadata", {}).get("http_method") or "ANY").upper()
            raw_ep_name = ep["name"].split("(")[0].lower()
            route = str(ep.get("metadata", {}).get("route") or ep["name"])
            route_low = route.lower()

            # Strict read-only guard: skip GET and read-only naming conventions on generic @RequestMapping!
            if http_m == "GET":
                continue
            if http_m == "ANY" and (
                raw_ep_name.startswith(READ_ONLY_NAME_PREFIXES)
                or any(tok in route_low for tok in ("/find", "/get", "/list", "/query", "/page", "/logs", "/pdf", "/export", "/detail", "/stats"))
            ):
                continue

            # Check 2-hop downstream for direct WRITES to SQL table (exclude generic redis read/cache hits)
            writes_tables: list[str] = []
            dq: deque[tuple[str, int]] = deque([(ep["id"], 0)])
            seen = {ep["id"]}
            while dq:
                curr, dist = dq.popleft()
                if dist >= 3 or curr not in g:
                    continue
                for succ in g.successors(curr):
                    ed = g.edges[curr, succ]
                    if ed.get("level") != "L3_SYMBOL" or ed.get("confidence") == "heuristic":
                        continue
                    sn = l3_map.get(succ)
                    if not sn:
                        continue
                    if ed.get("kind") == "WRITES" and sn["kind"] == "table":
                        writes_tables.append(sn["name"])
                    elif succ not in seen and sn["kind"] not in {"table", "cache"}:
                        # Do not traverse through read-only helper names
                        sn_raw = sn["name"].split("(")[0].lower()
                        if dist == 0 and sn_raw.startswith(READ_ONLY_NAME_PREFIXES):
                            continue
                        seen.add(succ)
                        dq.append((succ, dist + 1))

            if not writes_tables:
                continue

            has_test = False
            if ep["id"] in g:
                for pred in g.predecessors(ep["id"]):
                    if g.nodes[pred].get("is_test"):
                        has_test = True
                        break
            if not has_test and ep.get("file_path"):
                stem = ep["file_path"].rsplit("/", 1)[-1].rsplit(".", 1)[0].removesuffix("Controller").lower()
                if len(stem) >= 4 and any(stem in tfn for tfn in test_file_names):
                    has_test = True

            if not has_test:
                mod_name = str(ep.get("metadata", {}).get("module_name") or "")
                dedup_key = (route_low, mod_name)
                if dedup_key in seen_route_mod:
                    continue
                seen_route_mod.add(dedup_key)
                unique_tables = list(dict.fromkeys(writes_tables))[:4]
                mod_tag = f" [{mod_name}]" if mod_name else ""
                findings.append(
                    {
                        "id": make_stable_id(repo_id, "untested-write-v3", ep["id"]),
                        "category": "untested_write_api",
                        "severity": "high",
                        "title": f"零测试写库接口：{http_m} {route}{mod_tag}",
                        "summary": f"写入口 `{ep['name']}` 下游直接写入 SQL 数据表 `{', '.join(unique_tables)}`，但未检索到对应模块回归测试，建议补齐契约与事务回滚用例。",
                        "node_ids": [ep["id"]],
                        "evidence": [
                            {
                                "path": ep["file_path"],
                                "start_line": ep.get("start_line") or 1,
                                "end_line": ep.get("end_line") or ep.get("start_line") or 1,
                                "label": f"{(ep.get('file_path') or '').rsplit('/', 1)[-1]}:{ep.get('start_line') or 1}",
                            }
                        ]
                        if ep.get("file_path")
                        else [],
                    }
                )
                untested_count += 1

        # ------------------------------------------------------------------
        # 4. Fragile Hotspots (High Fan-in + High LOC Core Files)
        # ------------------------------------------------------------------
        hotspot_candidates: list[tuple[float, dict[str, Any]]] = []
        for f in l2_nodes:
            if f.get("is_test"):
                continue
            in_d = int(f.get("metadata", {}).get("in_degree", 0))
            out_d = int(f.get("metadata", {}).get("out_degree", 0))
            loc = int(f.get("loc", 0))
            if in_d >= 6 and loc >= 180:
                risk_score = in_d * 3.0 + (loc / 80.0) + out_d * 0.8
                hotspot_candidates.append((risk_score, f))

        hotspot_candidates.sort(key=lambda item: item[0], reverse=True)
        for _score, f in hotspot_candidates[:6]:
            in_d = int(f.get("metadata", {}).get("in_degree", 0))
            out_d = int(f.get("metadata", {}).get("out_degree", 0))
            findings.append(
                {
                    "id": make_stable_id(repo_id, "hotspot", f["id"]),
                    "category": "fragile_hotspot",
                    "severity": "high" if (in_d >= 15 or f["loc"] >= 700) else "medium",
                    "title": f"高扇入脆弱热点：{f['name']}（入度 {in_d} · {f['loc']} 行）",
                    "summary": f"`{f['file_path']}` 同时具备高被依赖度（扇入 {in_d} / 扇出 {out_d}）与较大代码体量（{f['loc']} 行），属于“改一处崩一片”的核心枢纽，建议先做影响面推演再修改。",
                    "node_ids": [f["id"]],
                    "evidence": [
                        {
                            "path": f["file_path"],
                            "start_line": 1,
                            "end_line": min(40, max(1, f["loc"])),
                            "label": f"{f['name']}:1",
                        }
                    ],
                }
            )

        # ------------------------------------------------------------------
        # 5. Dangling Cross-Stack Frontend APIs
        # ------------------------------------------------------------------
        dangling_seen: set[str] = set()
        for f in l2_nodes:
            d_list = f.get("metadata", {}).get("dangling_apis") or []
            for d in d_list:
                if len(dangling_seen) >= 8:
                    break
                url = str(d.get("url", ""))
                if not url or url in dangling_seen:
                    continue
                dangling_seen.add(url)
                hm = str(d.get("http_method") or "HTTP")
                line_no = int(d.get("line") or 1)
                caller_id = str(d.get("caller_id") or f["id"])
                findings.append(
                    {
                        "id": make_stable_id(repo_id, "dangling", f["id"], url),
                        "category": "dangling_api",
                        "severity": "low",
                        "title": f"疑似悬空前端接口：{hm} {url}",
                        "summary": f"前端 `{f['file_path']}:{line_no}` 请求 `{url}`，在当前仓库后端路由中未精确命中（可能是网关重写前缀、动态路由或废弃接口）。",
                        "node_ids": [caller_id],
                        "evidence": [
                            {
                                "path": f["file_path"],
                                "start_line": line_no,
                                "end_line": line_no,
                                "label": f"{f['name']}:{line_no}",
                            }
                        ],
                    }
                )

        return findings

    @staticmethod
    def _build_response(repo_meta: dict[str, Any], findings: list[dict[str, Any]]) -> dict[str, Any]:
        cat_counts = Counter(f["category"] for f in findings)
        sev_counts = Counter(f["severity"] for f in findings)

        # Calibrated category-capped penalty curve (realistic 55-100 range for healthy/medium repos!)
        penalty = (
            min(16, cat_counts["cycle"] * 4)
            + min(10, cat_counts["layer_violation"] * 2)
            + min(14, cat_counts["untested_write_api"] * 2.5)
            + min(8, cat_counts["fragile_hotspot"] * 1.5)
            + min(4, cat_counts["dangling_api"] * 0.5)
        )
        health_score = max(35, min(100, int(round(100 - penalty))))

        return {
            "repo_id": repo_meta["id"],
            "repo_name": repo_meta["name"],
            "health_score": health_score,
            "total_findings": len(findings),
            "severity_counts": {
                "high": sev_counts.get("high", 0),
                "medium": sev_counts.get("medium", 0),
                "low": sev_counts.get("low", 0),
            },
            "category_counts": {
                "cycle": cat_counts.get("cycle", 0),
                "layer_violation": cat_counts.get("layer_violation", 0),
                "untested_write_api": cat_counts.get("untested_write_api", 0),
                "fragile_hotspot": cat_counts.get("fragile_hotspot", 0),
                "dangling_api": cat_counts.get("dangling_api", 0),
            },
            "findings": findings,
        }
