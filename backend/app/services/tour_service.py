from __future__ import annotations

import json
import re
from typing import Any
import networkx as nx

from app.config import settings
from app.db.repository import AtlasRepository
from app.parser.base import make_stable_id
from app.services.graph_service import GraphService
from app.services.settings_service import SettingsService

HIGH_VALUE_FLOW_KEYWORDS = (
    "order", "booking", "submit", "reserve", "reschedule", "cancel",
    "chat", "stream", "orchestrator", "assistant", "rerank", "rag",
    "login", "auth", "quiz", "course", "work", "report", "consult",
)


class TourService:
    """
    V0.3 Deep End-to-End Business Flow Discovery:
    - Traces true 4-7 step end-to-end chains:
      [Frontend View/API] -> [HTTP Endpoint] -> [Service / Orchestrator] -> [Guard / SubService / DAO] -> [SQL Table / Redis Lock]
    - Never terminates prematurely at a 2-step `method -> redis:cache` link; instead traces full business spine
      and attaches touched SQL tables / Redis locks as terminal persistence steps!
    """

    def __init__(
        self,
        repo: AtlasRepository,
        graph_service: GraphService,
        settings_service: SettingsService,
    ) -> None:
        self.repo = repo
        self.graph_service = graph_service
        self.settings_service = settings_service

    def get_or_build_tours(self, repo_id: str, force_refresh: bool = False) -> list[dict[str, Any]]:
        repo_meta = self.repo.get_repo(repo_id)
        if not repo_meta:
            raise KeyError(f"Repository not found: {repo_id}")

        if not force_refresh:
            existing = self.repo.list_tours(repo_id)
            if existing:
                return self._attach_error_branches(repo_meta["root_path"], existing)

        tours = self._discover_tours(repo_id)
        llm_cfg = self.settings_service.get_runtime_llm_config()
        if llm_cfg.is_configured and tours:
            tours = self._enrich_tours_with_llm(tours, llm_cfg)

        self.repo.replace_tours(repo_id, tours)
        return self._attach_error_branches(repo_meta["root_path"], self.repo.list_tours(repo_id))

    @staticmethod
    def _attach_error_branches(repo_root: str, tours: list[dict[str, Any]]) -> list[dict[str, Any]]:
        from app.services.git_evolution_service import extract_error_branches_from_source

        for t in tours:
            for st in t.get("steps", []):
                if st.get("kind") in {"table", "cache"} or not st.get("file_path"):
                    st["error_branches"] = []
                else:
                    st["error_branches"] = extract_error_branches_from_source(
                        repo_root, st.get("file_path"), st.get("start_line"), st.get("end_line")
                    )
        return tours

    def _discover_tours(self, repo_id: str) -> list[dict[str, Any]]:
        g = self.graph_service.get_nx_graph(repo_id)
        l3_nodes = self.repo.get_nodes_by_level(repo_id, "L3_SYMBOL")
        if not l3_nodes:
            return []

        node_by_id = {n["id"]: n for n in l3_nodes}

        def is_non_prod(node: dict[str, Any]) -> bool:
            if node.get("is_test"):
                return True
            fp = (node.get("file_path") or "").lower()
            nm = (node.get("name") or "").lower()
            return any(
                k in fp
                for k in ("/mock", "mock.", "/seed", "seed.", "/fixture", "/__tests__", "/scripts/", "/e2e/", ".spec.", ".test.")
            ) or nm.startswith(("installmock", "createmock", "seedsession"))

        def is_valid_edge(u: str, v: str) -> bool:
            ed = g.edges[u, v]
            return ed.get("level") == "L3_SYMBOL" and ed.get("confidence") != "heuristic"

        # 1. Rank high-value entry points (HTTP endpoints, Vue handlers, core orchestrators)
        entries: list[tuple[float, dict[str, Any]]] = []
        for n in l3_nodes:
            if is_non_prod(n) or n["kind"] in {"class", "interface", "enum", "table", "cache"}:
                continue
            if n["id"] not in g:
                continue
            code_succs = [
                v
                for v in g.successors(n["id"])
                if v in node_by_id
                and is_valid_edge(n["id"], v)
                and not is_non_prod(node_by_id[v])
                and node_by_id[v]["kind"] not in {"table", "cache"}
            ]
            if not code_succs:
                continue

            hay = f"{n['name']} {n.get('file_path') or ''} {n.get('metadata', {}).get('route') or ''}".lower()
            score = float(len(code_succs))
            if n["kind"] == "endpoint":
                score += 10.0
                if (n.get("metadata", {}).get("http_method") or "").upper() in {"POST", "PUT", "DELETE"}:
                    score += 4.0
            if n.get("metadata", {}).get("ui_events") or n["language"] == "vue":
                score += 6.0
            if any(kw in hay for kw in HIGH_VALUE_FLOW_KEYWORDS):
                score += 5.5
            entries.append((score, n))

        entries.sort(key=lambda item: item[0], reverse=True)

        # 2. Trace deep multi-hop business spines (preferring code progression FIRST, then attaching SQL/Redis terminal!)
        raw_chains: list[tuple[float, list[str]]] = []
        for base_score, entry in entries[:90]:
            chain = self._trace_deep_business_spine(g, entry["id"], node_by_id, is_valid_edge, max_code_steps=5)
            if len(chain) < 2:
                continue

            # Prepend upstream frontend / API caller if entry is a backend endpoint
            if entry["kind"] == "endpoint" and entry["id"] in g:
                up_api = [
                    u
                    for u in g.predecessors(entry["id"])
                    if u in node_by_id
                    and not is_non_prod(node_by_id[u])
                    and is_valid_edge(u, entry["id"])
                    and g.edges[u, entry["id"]].get("kind") == "CALLS_API"
                ]
                if up_api:
                    chain = [up_api[0], *chain]
                    vue_up = [
                        v_u
                        for v_u in g.predecessors(up_api[0])
                        if v_u in node_by_id
                        and not is_non_prod(node_by_id[v_u])
                        and node_by_id[v_u].get("language") in {"vue", "typescript", "javascript"}
                        and is_valid_edge(v_u, up_api[0])
                    ]
                    if vue_up:
                        chain = [vue_up[0], *chain]

            chain = list(dict.fromkeys(chain))[:7]
            chain_score = self._score_chain(chain, node_by_id, g) + base_score * 0.25
            raw_chains.append((chain_score, chain))

        raw_chains.sort(key=lambda item: item[0], reverse=True)

        # Prefer rich chains (>= 4 steps) before falling back to shorter chains on tiny repos
        min_preferred = 4 if len(l3_nodes) >= 100 else 3
        long_chains = [item for item in raw_chains if len(item[1]) >= min_preferred]
        pool = long_chains if len(long_chains) >= 3 else raw_chains

        selected_chains: list[list[str]] = []
        used_route_roots: set[str] = set()
        used_core_nodes: set[str] = set()
        for _score, chain in pool:
            if len(selected_chains) >= 5:
                break
            code_only = [nid for nid in chain if node_by_id[nid]["kind"] not in {"table", "cache"}]
            overlap = sum(1 for nid in code_only if nid in used_core_nodes)
            if overlap >= max(2, len(code_only) // 2):
                continue

            ep = next((node_by_id[nid] for nid in chain if node_by_id[nid]["kind"] == "endpoint"), node_by_id[chain[0]])
            route_str = str(ep.get("metadata", {}).get("route") or ep.get("file_path") or "")
            root_seg = "/".join([s for s in route_str.split("/") if s][:2]).lower()
            if root_seg and root_seg in used_route_roots and len(selected_chains) >= 2:
                continue

            selected_chains.append(chain)
            used_core_nodes.update(code_only)
            if root_seg:
                used_route_roots.add(root_seg)

        return [self._format_tour(repo_id, idx, ch, node_by_id, g) for idx, ch in enumerate(selected_chains, start=1)]

    def _trace_deep_business_spine(
        self,
        g: nx.DiGraph,
        start_id: str,
        node_by_id: dict[str, dict[str, Any]],
        is_valid_edge,
        max_code_steps: int = 5,
    ) -> list[str]:
        """
        DFS/beam search for the richest code spine (Controller -> Service -> Guard/DAO)
        and THEN append up to 1 Redis/Lua cache + 1 SQL Table touched along the spine!
        """
        best_spine: list[str] = [start_id]
        best_val = -1.0

        def dfs(path: list[str], depth: int) -> None:
            nonlocal best_spine, best_val
            curr = path[-1]
            # Evaluate current path + reachable data targets
            data_targets = self._find_attached_data_nodes(g, path, node_by_id, is_valid_edge)
            distinct_files = len({node_by_id[p].get("file_path") for p in path})
            val = len(path) * 4.0 + distinct_files * 3.0 + len(data_targets) * 6.0
            if any(node_by_id[d]["kind"] == "table" for d in data_targets):
                val += 5.0
            if val > best_val:
                best_val = val
                best_spine = [*path, *data_targets]

            if depth >= max_code_steps or curr not in g:
                return

            # Rank next code-only steps (NEVER end prematurely on table/cache here!)
            cands: list[tuple[float, str]] = []
            curr_file = node_by_id[curr].get("file_path")
            for nxt in g.successors(curr):
                if nxt in path or nxt not in node_by_id or not is_valid_edge(curr, nxt):
                    continue
                n = node_by_id[nxt]
                if n.get("is_test") or n["kind"] in {"table", "cache", "enum"}:
                    continue
                # Skip trivial getters/setters in business tours
                raw_name = n["name"].split("(")[0]
                if n["kind"] == "method" and n["loc"] <= 4 and (
                    raw_name.startswith("get") or raw_name.startswith("set") or raw_name.startswith("is")
                ):
                    continue
                ed = g.edges[curr, nxt]
                w = 3.0 if ed.get("confidence") == "exact" else 1.5
                if ed.get("kind") in {"CALLS_API", "CALLS_RPC"}:
                    w += 7.0
                if n.get("file_path") != curr_file:
                    w += 4.5
                if any(kw in n["name"].lower() for kw in HIGH_VALUE_FLOW_KEYWORDS):
                    w += 2.5
                if n.get("metadata", {}).get("is_transactional"):
                    w += 2.5
                # Lookahead bonus if next step touches a SQL table or Redis
                if nxt in g and any(
                    v in node_by_id and node_by_id[v]["kind"] in {"table", "cache"}
                    for v in g.successors(nxt)
                ):
                    w += 4.0
                cands.append((w, nxt))

            cands.sort(key=lambda x: x[0], reverse=True)
            for _, nxt_id in cands[:2]:
                dfs([*path, nxt_id], depth + 1)

        dfs([start_id], 1)
        return best_spine

    @staticmethod
    def _find_attached_data_nodes(
        g: nx.DiGraph,
        code_path: list[str],
        node_by_id: dict[str, dict[str, Any]],
        is_valid_edge,
    ) -> list[str]:
        chosen_table: str | None = None
        chosen_cache: str | None = None
        # Inspect from deepest step backwards so terminal DAO/Guard data ops win
        for nid in reversed(code_path):
            if nid not in g:
                continue
            for succ in g.successors(nid):
                if succ not in node_by_id or not is_valid_edge(nid, succ):
                    continue
                sn = node_by_id[succ]
                ed = g.edges[nid, succ]
                if sn["kind"] == "table":
                    if chosen_table is None or ed.get("kind") == "WRITES":
                        chosen_table = succ
                elif sn["kind"] == "cache" and chosen_cache is None:
                    chosen_cache = succ
        out: list[str] = []
        if chosen_cache:
            out.append(chosen_cache)
        if chosen_table:
            out.append(chosen_table)
        return out

    @staticmethod
    def _score_chain(chain: list[str], node_by_id: dict[str, dict[str, Any]], g: nx.DiGraph) -> float:
        code_steps = [nid for nid in chain if node_by_id[nid]["kind"] not in {"table", "cache"}]
        score = float(len(code_steps) * 4.5 + len(chain) * 2.0)
        langs = {node_by_id[nid].get("language") for nid in code_steps}
        kinds = {node_by_id[nid].get("kind") for nid in chain}
        files = {node_by_id[nid].get("file_path") for nid in code_steps}
        score += len(files) * 3.0
        if len(langs) >= 2:
            score += 9.0
        if "endpoint" in kinds:
            score += 6.0
        if "table" in kinds:
            score += 8.0
        if "cache" in kinds:
            score += 4.5
        for u, v in zip(chain, chain[1:]):
            if g.has_edge(u, v) and g.edges[u, v].get("kind") in {"CALLS_API", "CALLS_RPC", "WRITES"}:
                score += 4.5
        return score

    @staticmethod
    def _format_tour(
        repo_id: str,
        idx: int,
        chain: list[str],
        node_by_id: dict[str, dict[str, Any]],
        g: nx.DiGraph,
    ) -> dict[str, Any]:
        nodes = [node_by_id[nid] for nid in chain]
        endpoint = next((n for n in nodes if n["kind"] == "endpoint"), None)
        tables = [n["name"] for n in nodes if n["kind"] == "table"]
        caches = [n["name"] for n in nodes if n["kind"] == "cache"]

        if endpoint and endpoint.get("metadata", {}).get("route"):
            route = str(endpoint["metadata"]["route"])
            http_m = str(endpoint["metadata"].get("http_method") or "HTTP")
            title = f"主链路 {idx}：{endpoint['name']}（{http_m} {route}）"
        else:
            title = f"主链路 {idx}：{nodes[0]['name']} → {nodes[-1]['name']}"

        tags: list[str] = []
        if any(n["language"] in {"vue", "typescript", "javascript"} for n in nodes) and any(
            n["language"] in {"java", "python"} for n in nodes
        ):
            tags.append("前后端全栈")
        if caches:
            tags.append(f"缓存/锁 {', '.join(caches[:1])}")
        if tables:
            tags.append(f"SQL 表 {', '.join(tables[:2])}")

        desc = (
            f"共 {len(nodes)} 步端到端链路：{' → '.join(n['name'] for n in nodes[:4])}"
            + ("..." if len(nodes) > 4 else "")
            + (f"（{' · '.join(tags)}）" if tags else "")
        )

        steps: list[dict[str, Any]] = []
        for step_i, n in enumerate(nodes, start=1):
            meta = n.get("metadata", {})
            prev_n = nodes[step_i - 2] if step_i > 1 else None
            next_n = nodes[step_i] if step_i < len(nodes) else None
            edge_kind = None
            if prev_n and g.has_edge(prev_n["id"], n["id"]):
                edge_kind = g.edges[prev_n["id"], n["id"]].get("kind")
            elif n["kind"] in {"table", "cache"}:
                # Find which earlier step in chain touched this data node
                for earlier in reversed(nodes[: step_i - 1]):
                    if g.has_edge(earlier["id"], n["id"]):
                        edge_kind = g.edges[earlier["id"], n["id"]].get("kind")
                        break

            step_title = f"第 {step_i} 步：{n['name']}"
            if n["kind"] == "endpoint":
                step_title = f"第 {step_i} 步：接口入口 {meta.get('http_method') or ''} {meta.get('route') or n['name']}"
            elif n["kind"] == "table":
                step_title = f"第 {step_i} 步：SQL 数据表 `{n['name']}`"
            elif n["kind"] == "cache":
                step_title = f"第 {step_i} 步：Redis 缓存/锁 `{n['name']}`"

            if n["kind"] == "endpoint":
                nar_beg = f"外部或前端请求命中 `{meta.get('route') or n['name']}` 后先进入这里，完成参数接收与权限检查，再交给下一步 `{next_n['name'] if next_n else '业务服务'}`。"
                nar_pro = f"HTTP 契约边界（{meta.get('http_method') or 'ANY'} {meta.get('route') or ''}，位于 `{n.get('file_path')}:{n.get('start_line')}`），向下编排 `{next_n['name'] if next_n else '下游服务'}`。"
            elif n["kind"] == "table":
                op_cn = "写入变更" if edge_kind == "WRITES" else "查询读取"
                nar_beg = f"这条业务链路最终落到数据库表 `{n['name']}` 执行{op_cn}，确保关键业务状态持久化落盘。"
                nar_pro = f"持久化数据表 `{n['name']}`（{edge_kind or 'SQL'}），修改字段或索引时需同步核对该表所有读写入口。"
            elif n["kind"] == "cache":
                nar_beg = f"通过 Redis（`{n['name']}`）进行高速缓存或原子并发拦截，防止高并发请求直接打穿底层数据库。"
                nar_pro = f"缓存/并发原语 `{n['name']}`（{edge_kind or 'REDIS'}），需关注异常回滚、TTL 失效与主库对账一致性。"
            else:
                next_hint = f"，随后调用 `{next_n['name']}`" if next_n else ""
                tx_hint = "（包含事务保护）" if meta.get("is_transactional") else ""
                nar_beg = f"在 `{n['name']}` 中执行核心业务逻辑{tx_hint}{next_hint}。{meta.get('docstring') or ''}".strip()
                next_arrow = f" → {next_n['name']}" if next_n else ""
                nar_pro = (
                    f"{n['kind']} `{n['qualified_name']}`（{n['loc']} 行，入度 {meta.get('in_degree', 0)} / 出度 {meta.get('out_degree', 0)}）"
                    f"{' · @Transactional' if meta.get('is_transactional') else ''}{next_arrow}。"
                )

            steps.append(
                {
                    "step": step_i,
                    "node_id": n["id"],
                    "name": n["name"],
                    "kind": n["kind"],
                    "language": n.get("language"),
                    "title": step_title,
                    "narrative_beginner": nar_beg,
                    "narrative_engineer": nar_pro,
                    "file_path": n.get("file_path"),
                    "start_line": n.get("start_line") or 1,
                    "end_line": n.get("end_line") or n.get("start_line") or 1,
                    "edge_from_prev": edge_kind,
                }
            )

        return {
            "id": make_stable_id(repo_id, "tour-v3", ",".join(chain)),
            "title": title,
            "description": desc,
            "source": "auto",
            "steps": steps,
        }

    def _enrich_tours_with_llm(self, tours: list[dict[str, Any]], llm_cfg) -> list[dict[str, Any]]:
        try:
            from openai import OpenAI

            compact = [
                {
                    "id": t["id"],
                    "current_title": t["title"],
                    "steps": [{"name": s["name"], "kind": s["kind"], "file": s["file_path"]} for s in t["steps"]],
                }
                for t in tours
            ]
            client = OpenAI(
                api_key=llm_cfg.effective_api_key,
                base_url=llm_cfg.base_url,
                timeout=settings.llm_timeout_seconds,
            )
            resp = client.chat.completions.create(
                model=llm_cfg.chat_model,
                messages=[
                    {"role": "system", "content": "输出严格 JSON，不要包含 Markdown 围栏。"},
                    {
                        "role": "user",
                        "content": (
                            "请把以下自动发现的端到端代码调用链润色成让开发者秒懂的中文业务主链路标题与 1 句话导读。\n"
                            f"输入：{json.dumps(compact, ensure_ascii=False)}\n"
                            '返回格式：{"tours": [{"id": "...", "title": "精炼中文业务标题(<=24字)", "description": "一句话说明这条链路解决什么业务问题"}]}'
                        ),
                    },
                ],
                temperature=0.2,
            )
            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", (resp.choices[0].message.content or "").strip(), flags=re.S)
            data = json.loads(raw)
            by_id = {item["id"]: item for item in data.get("tours", []) if isinstance(item, dict) and item.get("id")}
            for t in tours:
                if t["id"] in by_id:
                    t["title"] = str(by_id[t["id"]].get("title") or t["title"])[:52]
                    t["description"] = str(by_id[t["id"]].get("description") or t["description"])[:180]
                    t["source"] = "llm"
        except Exception:
            pass
        return tours
