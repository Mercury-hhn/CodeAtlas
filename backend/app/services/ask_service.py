from __future__ import annotations

import json
import re
from typing import Any, Iterator
import networkx as nx

from app.config import settings
from app.db.repository import AtlasRepository
from app.services.explain_service import ExplainService
from app.services.graph_service import GraphService
from app.services.settings_service import SettingsService
from app.services.source_service import SourceService

# Bilingual intent glossary so Chinese business queries hit real English/Java/Vue symbols even offline!
CN_TO_CODE_HINTS: dict[str, list[str]] = {
    "预约": ["order", "booking", "appointment", "reserve", "schedule"],
    "超卖": ["deduct", "inventory", "stock", "lua", "lock", "guard", "order", "quota"],
    "库存": ["inventory", "stock", "quota", "ordersetting", "guard"],
    "改期": ["reschedule", "booking", "order"],
    "取消": ["cancel", "rollback", "refund"],
    "支付": ["pay", "payment", "order"],
    "登录": ["login", "auth", "token", "jwt", "security"],
    "权限": ["auth", "permission", "role", "security", "access"],
    "助手": ["assistant", "chat", "turn", "orchestrator", "ai"],
    "流式": ["stream", "sse", "emitter", "orchestrator", "turn"],
    "对话": ["chat", "turn", "session", "assistant", "message"],
    "重排": ["rerank", "rag", "vector", "chunk", "retrieval"],
    "记忆": ["memory", "suggestion", "confirm"],
    "证据": ["evidence", "citation", "reference", "source"],
    "课程": ["course", "learn", "chapter", "lesson"],
    "测验": ["quiz", "exam", "question", "grade", "submit"],
    "作业": ["work", "assignment", "submit", "grade"],
    "报告": ["report", "advice", "health"],
    "护栏": ["guard", "guardrail", "safety", "filter", "llm"],
    "缓存": ["redis", "cache", "lua", "lock"],
    "数据库": ["dao", "mapper", "table", "sql", "repository"],
    "并发": ["concurrency", "lock", "lua", "cas", "atomic", "idempot"],
}


class AskService:
    """
    Hybrid GraphRAG "Ask-the-Atlas" GPS engine over SSE:
    1) Lexical + bilingual glossary + optional LLM keyword expansion -> top seed L3 nodes
    2) NetworkX connecting subgraph expansion (6-14 real nodes)
    3) Streams: `subgraph` (lights up canvas!) -> `answer` -> `sequence` -> verified `evidence` -> `done`
    """

    def __init__(
        self,
        repo: AtlasRepository,
        graph_service: GraphService,
        source_service: SourceService,
        explain_service: ExplainService,
        settings_service: SettingsService,
    ) -> None:
        self.repo = repo
        self.graph_service = graph_service
        self.source_service = source_service
        self.explain_service = explain_service
        self.settings_service = settings_service

    def _extract_search_tokens(self, question: str) -> list[str]:
        tokens: list[str] = []
        # English / code identifiers
        for w in re.findall(r"[a-zA-Z_][a-zA-Z0-9_/-]{1,40}", question):
            lw = w.lower().strip("/")
            if len(lw) >= 2 and lw not in {"how", "what", "why", "the", "and", "for", "with"}:
                tokens.append(lw)
        # Bilingual CN -> EN business intent expansion
        for cn_kw, en_list in CN_TO_CODE_HINTS.items():
            if cn_kw in question:
                tokens.extend(en_list)
        return list(dict.fromkeys(tokens))[:18]

    def retrieve_subgraph(self, repo_id: str, question: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
        tokens = self._extract_search_tokens(question)
        l3_nodes = self.repo.get_nodes_by_level(repo_id, "L3_SYMBOL")
        if not l3_nodes:
            return [], [], tokens

        node_by_id = {n["id"]: n for n in l3_nodes}
        scored: list[tuple[float, dict[str, Any]]] = []

        for n in l3_nodes:
            haystack = " ".join(
                [
                    n["name"],
                    n["qualified_name"],
                    n.get("file_path") or "",
                    str(n.get("metadata", {}).get("route") or ""),
                    str(n.get("metadata", {}).get("docstring") or ""),
                ]
            ).lower()
            score = 0.0
            for tok in tokens:
                if tok in n["name"].lower():
                    score += 5.0
                elif tok in haystack:
                    score += 2.2
            if score <= 0:
                continue
            if n.get("is_test"):
                score *= 0.45
            if n["kind"] == "endpoint":
                score += 2.0
            if n["kind"] in {"table", "cache"}:
                score += 2.5
            deg = int(n.get("metadata", {}).get("in_degree", 0)) + int(n.get("metadata", {}).get("out_degree", 0))
            score += min(3.0, deg * 0.25)
            scored.append((score, n))

        scored.sort(key=lambda item: item[0], reverse=True)
        seeds = [n for _, n in scored[:5]]
        if not seeds:
            # Fallback to highest-connected non-test symbols
            fallback = sorted(
                [n for n in l3_nodes if not n.get("is_test")],
                key=lambda n: int(n.get("metadata", {}).get("in_degree", 0)) + int(n.get("metadata", {}).get("out_degree", 0)),
                reverse=True,
            )[:4]
            seeds = fallback

        g = self.graph_service.get_nx_graph(repo_id)
        undir = g.to_undirected()
        selected_ids: list[str] = [s["id"] for s in seeds]
        selected_set = set(selected_ids)
        max_nodes = 12

        # Connect seed pairs via shortest path in undirected L3 graph (Steiner-like bridge)
        for i in range(len(seeds)):
            for j in range(i + 1, len(seeds)):
                if len(selected_set) >= max_nodes:
                    break
                u, v = seeds[i]["id"], seeds[j]["id"]
                if u in undir and v in undir:
                    try:
                        path = nx.shortest_path(undir, u, v)
                        if len(path) <= 5:
                            for pid in path:
                                if pid in node_by_id and pid not in selected_set and len(selected_set) < max_nodes:
                                    selected_set.add(pid)
                                    selected_ids.append(pid)
                    except nx.NetworkXNoPath:
                        pass

        # Expand 1-hop high-signal neighbors (callers, callees, SQL tables, Redis caches)
        for sid in list(selected_ids):
            if len(selected_set) >= max_nodes or sid not in g:
                break
            neighbors = list(g.successors(sid)) + list(g.predecessors(sid))
            for nb in neighbors:
                if nb in selected_set or nb not in node_by_id:
                    continue
                if node_by_id[nb].get("is_test"):
                    continue
                ed = g.edges[sid, nb] if g.has_edge(sid, nb) else g.edges[nb, sid]
                if ed.get("level") == "L3_SYMBOL" and ed.get("confidence") != "heuristic":
                    selected_set.add(nb)
                    selected_ids.append(nb)
                    if len(selected_set) >= max_nodes:
                        break

        sub_nodes = []
        seed_set = {s["id"] for s in seeds}
        for nid in selected_ids:
            n = dict(node_by_id[nid])
            n["metadata"] = {**n.get("metadata", {}), "is_focus": nid in seed_set}
            sub_nodes.append(n)

        sub_edges: list[dict[str, Any]] = []
        for u in selected_set:
            if u not in g:
                continue
            for v in g.successors(u):
                if v not in selected_set:
                    continue
                ed = g.edges[u, v]
                if ed.get("level") == "L3_SYMBOL" and ed.get("confidence") != "heuristic":
                    sub_edges.append(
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
                        }
                    )

        return sub_nodes, sub_edges, tokens

    def stream_ask_sse(
        self,
        repo_id: str,
        question: str,
        persona: str = "beginner",
        history: list[dict[str, str]] | None = None,
        pinned_node_ids: list[str] | None = None,
    ) -> Iterator[str]:
        repo_meta = self.repo.get_repo(repo_id)
        if not repo_meta:
            raise KeyError(f"Repository not found: {repo_id}")

        repo_root = repo_meta["root_path"]
        sub_nodes, sub_edges, tokens = self.retrieve_subgraph(repo_id, question)

        # In multi-turn follow-up mode, merge pinned subgraph nodes so continuity is preserved!
        if pinned_node_ids:
            existing_ids = {n["id"] for n in sub_nodes}
            pinned_nodes = self.repo.get_nodes_by_ids(repo_id, pinned_node_ids[:8])
            for pn in pinned_nodes:
                if pn["id"] not in existing_ids and len(sub_nodes) < 14:
                    sub_nodes.append(pn)
                    existing_ids.add(pn["id"])
            g = self.graph_service.get_nx_graph(repo_id)
            seen_e = {e["id"] for e in sub_edges}
            for u in existing_ids:
                if u not in g:
                    continue
                for v in g.successors(u):
                    if v in existing_ids:
                        ed = g.edges[u, v]
                        if ed.get("level") == "L3_SYMBOL" and ed.get("confidence") != "heuristic" and ed["id"] not in seen_e:
                            seen_e.add(ed["id"])
                            sub_edges.append(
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
                                }
                            )

        # Event 1: Subgraph immediately lights up the React Flow canvas!
        yield f"event: subgraph\ndata: {json.dumps({'nodes': sub_nodes, 'edges': sub_edges, 'matched_tokens': tokens[:8]}, ensure_ascii=False)}\n\n"

        code_contexts: list[str] = []
        raw_citations: list[dict[str, Any]] = []
        for n in sub_nodes[:6]:
            fp = n.get("file_path")
            if fp and n["kind"] not in {"table", "cache"}:
                s = n.get("start_line") or 1
                e = min(n.get("end_line") or s, s + 45)
                raw_citations.append({"path": fp, "start_line": s, "end_line": e, "label": f"{fp.rsplit('/', 1)[-1]}:{s}"})
                try:
                    fd = self.source_service.read_file(repo_root, fp, start_line=s, end_line=e, context_lines=4)
                    snippet = "\n".join(f"{ln['line']}: {ln['text']}" for ln in fd["lines"][:40])
                    code_contexts.append(f"### {n['qualified_name']} ({fp}:{s}-{e})\n{snippet}")
                except Exception:
                    pass

        llm_cfg = self.settings_service.get_runtime_llm_config()
        answer_text = ""
        sequence_steps: list[dict[str, Any]] = []
        source_mode = "static_fallback"
        used_model: str | None = None

        if llm_cfg.is_configured and sub_nodes:
            llm_out = self._try_llm_ask(
                question=question,
                persona=persona,
                llm_cfg=llm_cfg,
                sub_nodes=sub_nodes,
                sub_edges=sub_edges,
                code_contexts=code_contexts,
                history=history or [],
            )
            if llm_out is not None:
                answer_text = llm_out["answer"]
                sequence_steps = llm_out["sequence"]
                if llm_out.get("evidence"):
                    raw_citations = llm_out["evidence"] + raw_citations
                source_mode = "llm"
                used_model = llm_cfg.chat_model

        if not answer_text:
            answer_text, sequence_steps = self._static_ask_fallback(question, persona, sub_nodes, sub_edges)

        verified_ev, rejected = self.explain_service.verify_evidence_items(repo_root, raw_citations)

        yield f"event: answer\ndata: {json.dumps({'question': question, 'persona': persona, 'source': source_mode, 'model': used_model, 'answer': answer_text}, ensure_ascii=False)}\n\n"
        yield f"event: sequence\ndata: {json.dumps({'steps': sequence_steps}, ensure_ascii=False)}\n\n"
        yield f"event: evidence\ndata: {json.dumps({'items': verified_ev[:8], 'rejected_count': rejected}, ensure_ascii=False)}\n\n"
        yield f"event: done\ndata: {json.dumps({'source': source_mode, 'model': used_model, 'node_count': len(sub_nodes)}, ensure_ascii=False)}\n\n"

    def _try_llm_ask(
        self,
        *,
        question: str,
        persona: str,
        llm_cfg,
        sub_nodes: list[dict[str, Any]],
        sub_edges: list[dict[str, Any]],
        code_contexts: list[str],
        history: list[dict[str, str]] | None = None,
    ) -> dict[str, Any] | None:
        try:
            from openai import OpenAI

            node_map = {n["id"]: n["name"] for n in sub_nodes}
            edge_lines = [
                f"{node_map.get(e['source_id'], e['source_id'])} --[{e['kind']}/{e['confidence']}]--> {node_map.get(e['target_id'], e['target_id'])}"
                for e in sub_edges[:24]
            ]
            history_block = ""
            if history:
                hist_lines = [f"{m.get('role', 'user')}: {str(m.get('content', ''))[:260]}" for m in history[-4:]]
                history_block = "历史对话上下文：\n" + "\n".join(hist_lines) + "\n\n"

            tone = (
                "请用通俗清晰的大白话回答，帮新手一步步听懂这条业务链路是怎么跑通的。"
                if persona == "beginner"
                else "请从架构师视角深入分析，给出精准的调用顺序、事务/锁/数据表边界与潜在风险。"
            )
            prompt = (
                f"{tone}\n{history_block}当前用户问题：{question}\n\n"
                f"已通过静态图谱召回的真实调用拓扑：\n" + "\n".join(edge_lines) + "\n\n"
                "相关真实源码切片：\n" + "\n\n".join(code_contexts)[:6500] + "\n\n"
                "严格返回 JSON：\n"
                "{\n"
                '  "answer": "清晰的分段中文解答（直击本质，不编造未出现的代码）",\n'
                '  "sequence": [{"step": 1, "actor": "节点/类名", "action": "这一步做什么", "file_path": "相对路径", "line": 1}],\n'
                '  "evidence": [{"path": "相对路径", "start_line": 1, "end_line": 5, "label": "文件名:行号"}]\n'
                "}"
            )
            client = OpenAI(
                api_key=llm_cfg.effective_api_key,
                base_url=llm_cfg.base_url,
                timeout=min(18.0, settings.llm_timeout_seconds),
                max_retries=0,
            )
            resp = client.chat.completions.create(
                model=llm_cfg.chat_model,
                messages=[
                    {"role": "system", "content": "仅依据提供的静态图谱与真实代码回答，输出严格 JSON。"},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.2,
            )
            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", (resp.choices[0].message.content or "").strip(), flags=re.S)
            data = json.loads(raw)
            return {
                "answer": str(data.get("answer", "")).strip(),
                "sequence": data.get("sequence", [])[:8],
                "evidence": data.get("evidence", [])[:8],
            }
        except Exception:
            return None

    @staticmethod
    def _static_ask_fallback(
        question: str,
        persona: str,
        sub_nodes: list[dict[str, Any]],
        sub_edges: list[dict[str, Any]],
    ) -> tuple[str, list[dict[str, Any]]]:
        if not sub_nodes:
            return f"未在当前代码库中检索到与「{question}」直接相关的符号，请尝试使用具体接口名、类名或英文关键字。", []

        endpoints = [n for n in sub_nodes if n["kind"] == "endpoint"]
        tables = [n["name"] for n in sub_nodes if n["kind"] == "table"]
        caches = [n["name"] for n in sub_nodes if n["kind"] == "cache"]
        core_names = [n["name"] for n in sub_nodes if n["kind"] not in {"table", "cache"}][:5]

        ep_desc = (
            f"涉及入口接口 {', '.join(str(e.get('metadata', {}).get('route') or e['name']) for e in endpoints[:2])}；"
            if endpoints
            else ""
        )
        data_desc = ""
        if caches or tables:
            data_desc = f"底层涉及缓存/锁 [{', '.join(caches) or '无'}] 与数据表 [{', '.join(tables) or '无'}]。"

        if persona == "beginner":
            answer = (
                f"已围绕你的问题「{question}」在画布上点亮 {len(sub_nodes)} 个核心代码节点（{len(sub_edges)} 条真实调用关系）。\n"
                f"{ep_desc}核心流转依次经过：{' → '.join(core_names)}。{data_desc}\n"
                "提示：在右上角配置 AI 模型 Key 后，此处将升级为大白话深度语义解说与风险诊断。"
            )
        else:
            answer = (
                f"[GraphRAG 静态子图召回] 命中 {len(sub_nodes)} 节点 / {len(sub_edges)} 条高置信边。\n"
                f"{ep_desc}关键链路节点：{', '.join(core_names)}。{data_desc}\n"
                "点击下方调用时序步骤或证据标签可直接跳转精确源码行，或配置 LLM 解锁深度语义综合解答。"
            )

        steps: list[dict[str, Any]] = []
        node_by_id = {n["id"]: n for n in sub_nodes}
        # Order sequence by topological flow if possible
        ordered_ids: list[str] = []
        for e in sub_edges:
            if e["source_id"] not in ordered_ids:
                ordered_ids.append(e["source_id"])
            if e["target_id"] not in ordered_ids:
                ordered_ids.append(e["target_id"])
        for n in sub_nodes:
            if n["id"] not in ordered_ids:
                ordered_ids.append(n["id"])

        for idx, nid in enumerate(ordered_ids[:7], start=1):
            n = node_by_id.get(nid)
            if not n:
                continue
            route = n.get("metadata", {}).get("route")
            action = (
                f"接口路由 {n.get('metadata', {}).get('http_method') or ''} {route}"
                if route
                else f"{n['kind']} · {n.get('metadata', {}).get('signature') or n['qualified_name']}"
            )
            steps.append(
                {
                    "step": idx,
                    "node_id": n["id"],
                    "actor": n["name"],
                    "action": action,
                    "file_path": n.get("file_path"),
                    "line": n.get("start_line") or 1,
                }
            )
        return answer, steps
