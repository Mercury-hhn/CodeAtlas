from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Iterator

from app.config import settings
from app.db.repository import AtlasRepository
from app.services.impact_service import ImpactService
from app.services.settings_service import RuntimeLlmConfig, SettingsService
from app.services.source_service import SourceService

EXPLAIN_PROMPT_VERSION = "explain-v2"


class ExplainService:
    """
    GraphRAG node explainer over SSE (V0.2) with:
    - Hot-reloadable LLM config via SettingsService
    - Dual persona ("beginner" plain-language vs "engineer" architecture depth)
    - Strict file:line anti-hallucination verification
    - Rich deterministic static fallback with SQL/Redis/Transaction awareness
    """

    def __init__(
        self,
        repo: AtlasRepository,
        source_service: SourceService,
        impact_service: ImpactService,
        settings_service: SettingsService,
    ) -> None:
        self.repo = repo
        self.source_service = source_service
        self.impact_service = impact_service
        self.settings_service = settings_service

    def verify_evidence_items(
        self,
        repo_root: str,
        raw_items: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], int]:
        verified: list[dict[str, Any]] = []
        rejected = 0
        seen: set[tuple[str, int, int]] = set()

        for item in raw_items:
            if not isinstance(item, dict):
                rejected += 1
                continue
            rel_path = str(item.get("path", "")).strip()
            try:
                s_line = int(item.get("start_line", 0))
                e_line = int(item.get("end_line", s_line))
            except (TypeError, ValueError):
                rejected += 1
                continue

            ok, _total = self.source_service.validate_citation(repo_root, rel_path, s_line, e_line)
            if not ok:
                rejected += 1
                continue

            norm_path = rel_path.replace("\\", "/")
            key = (norm_path, s_line, e_line)
            if key in seen:
                continue
            seen.add(key)
            label = str(item.get("label") or f"{norm_path.rsplit('/', 1)[-1]}:{s_line}")
            verified.append(
                {
                    "path": norm_path,
                    "start_line": s_line,
                    "end_line": e_line,
                    "label": label,
                    "verified": True,
                }
            )
        return verified, rejected

    def build_explain_payload(
        self,
        repo_id: str,
        node_id: str,
        mode: str = "architecture",
        persona: str = "engineer",
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        repo_meta = self.repo.get_repo(repo_id)
        if not repo_meta:
            raise KeyError(f"Repository not found: {repo_id}")
        node = self.repo.get_node(repo_id, node_id)
        if not node:
            raise KeyError(f"Node not found: {node_id}")

        repo_root = repo_meta["root_path"]
        snippet_text = ""
        snippet_sha = "nofile"
        if node.get("file_path") and node["level"] != "L1_MODULE" and node["kind"] not in {"table", "cache"}:
            try:
                s_line = node.get("start_line") or 1
                e_line = min((node.get("end_line") or s_line), s_line + 249)
                file_data = self.source_service.read_file(
                    repo_root,
                    node["file_path"],
                    start_line=s_line,
                    end_line=e_line,
                    context_lines=10,
                )
                snippet_text = "\n".join(
                    f"{ln['line']}: {ln['text']}" for ln in file_data["lines"][:250]
                )
                snippet_sha = file_data["content_sha256"]
            except Exception:
                snippet_sha = hashlib.sha256(node["qualified_name"].encode("utf-8")).hexdigest()[:16]
        else:
            snippet_sha = hashlib.sha256(
                f"{node['qualified_name']}:{node.get('loc', 0)}".encode("utf-8")
            ).hexdigest()[:16]

        llm_cfg = self.settings_service.get_runtime_llm_config()
        model_tag = f"llm:{llm_cfg.chat_model}" if llm_cfg.is_configured else "offline"
        cache_key = f"{EXPLAIN_PROMPT_VERSION}:{repo_id}:{node_id}:{mode}:{persona}:{model_tag}:{snippet_sha}"

        if not force_refresh:
            cached = self.repo.get_ai_cache(cache_key)
            if cached is not None:
                return {**cached, "cached": True}

        edges = self.repo.get_edges_for_node(repo_id, node_id, include_heuristic=False)
        neighbor_ids = {
            e["source_id"] if e["target_id"] == node_id else e["target_id"]
            for e in edges
        }
        neighbors = {n["id"]: n for n in self.repo.get_nodes_by_ids(repo_id, neighbor_ids)}
        incoming = [
            (neighbors[e["source_id"]], e)
            for e in edges
            if e["target_id"] == node_id and e["source_id"] in neighbors
        ]
        outgoing = [
            (neighbors[e["target_id"]], e)
            for e in edges
            if e["source_id"] == node_id and e["target_id"] in neighbors
        ]

        related_tests: list[dict[str, Any]] = []
        try:
            imp = self.impact_service.analyze_impact(repo_id, node_id, depth=2, include_heuristic=False)
            related_tests = imp.get("related_tests", [])[:6]
        except Exception:
            related_tests = []

        payload: dict[str, Any] | None = None
        if llm_cfg.is_configured:
            payload = self._try_llm_explain(
                repo_root=repo_root,
                node=node,
                mode=mode,
                persona=persona,
                llm_cfg=llm_cfg,
                snippet_text=snippet_text,
                incoming=incoming,
                outgoing=outgoing,
                related_tests=related_tests,
            )

        if payload is None:
            payload = self._static_fallback_explain(
                repo_root=repo_root,
                node=node,
                mode=mode,
                persona=persona,
                snippet_text=snippet_text,
                incoming=incoming,
                outgoing=outgoing,
                related_tests=related_tests,
            )

        self.repo.set_ai_cache(cache_key, repo_id, node_id, payload)
        return {**payload, "cached": False}

    def stream_explain_sse(
        self,
        repo_id: str,
        node_id: str,
        mode: str = "architecture",
        persona: str = "engineer",
        force_refresh: bool = False,
    ) -> Iterator[str]:
        payload = self.build_explain_payload(repo_id, node_id, mode, persona, force_refresh)
        events = [
            ("summary", payload["summary_event"]),
            ("dataflow", payload["dataflow_event"]),
            ("evidence", payload["evidence_event"]),
            ("risks", payload["risks_event"]),
            (
                "done",
                {
                    "cached": payload.get("cached", False),
                    "source": payload["summary_event"].get("source", "static_fallback"),
                    "model": payload["summary_event"].get("model"),
                    "persona": persona,
                },
            ),
        ]
        for event_name, data in events:
            yield f"event: {event_name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

    def _try_llm_explain(
        self,
        *,
        repo_root: str,
        node: dict[str, Any],
        mode: str,
        persona: str,
        llm_cfg: RuntimeLlmConfig,
        snippet_text: str,
        incoming: list[tuple[dict[str, Any], dict[str, Any]]],
        outgoing: list[tuple[dict[str, Any], dict[str, Any]]],
        related_tests: list[dict[str, Any]],
    ) -> dict[str, Any] | None:
        try:
            from openai import OpenAI
        except Exception:
            return None

        in_summary = [f"{n['name']} ({e['kind']}, {n.get('file_path')}:{n.get('start_line')})" for n, e in incoming[:8]]
        out_summary = [f"{n['name']} ({e['kind']}, {n.get('file_path')}:{n.get('start_line')})" for n, e in outgoing[:8]]

        persona_inst = (
            "你正在向一名刚接手项目的新手/业务开发者讲解：请用通俗清晰的大白话，重点讲清【业务作用】【为什么要这样写】【删掉或改坏会出什么业务事故】，少用空洞术语。"
            if persona == "beginner"
            else "你正在向一名资深后端/全栈架构师做技术剖析：聚焦【并发安全/事务边界】【跨栈契约与数据表读写】【隐含假设与改造风险】【高频面试/评审深挖点】。"
        )

        prompt = (
            f"{persona_inst}\n"
            f"节点：{node['qualified_name']}（层级：{node['level']}，类型：{node['kind']}，文件：{node.get('file_path')}）。\n"
            f"上游调用者：{in_summary}\n"
            f"下游依赖与数据面：{out_summary}\n"
            f"真实源码片段（带行号）：\n{snippet_text[:4800]}\n\n"
            "请返回严格 JSON：\n"
            "{\n"
            '  "summary": "2-4句高密度中文核心解读",\n'
            '  "role_tags": ["角色标签1", "特征标签2"],\n'
            '  "steps": ["执行步骤1", "执行步骤2", "执行步骤3"],\n'
            '  "evidence": [{"path": "相对路径", "start_line": 1, "end_line": 5, "label": "文件名:行号"}],\n'
            '  "risks": ["改动风险或面试追问1", "改动风险或面试追问2"]\n'
            "}"
        )

        try:
            client = OpenAI(
                api_key=llm_cfg.effective_api_key,
                base_url=llm_cfg.base_url,
                timeout=settings.llm_timeout_seconds,
            )
            resp = client.chat.completions.create(
                model=llm_cfg.chat_model,
                messages=[
                    {"role": "system", "content": "你是严谨的架构分析引擎，仅依据提供的真实代码输出严格 JSON，不要包含 Markdown 代码围栏。"},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.2,
            )
            raw = (resp.choices[0].message.content or "").strip()
            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.S)
            data = json.loads(raw)
            verified_ev, rejected = self.verify_evidence_items(repo_root, data.get("evidence", []))
            if not verified_ev:
                fallback_ev, _ = self._collect_static_evidence(repo_root, node, incoming, outgoing)
                verified_ev = fallback_ev

            mermaid = self._build_mermaid(node, incoming, outgoing)
            return {
                "summary_event": {
                    "title": f"{node['name']} · {'大白话业务解读' if persona == 'beginner' else '架构深度剖析'}",
                    "summary": str(data.get("summary", "")).strip(),
                    "mode": mode,
                    "persona": persona,
                    "source": "llm",
                    "model": llm_cfg.chat_model,
                    "role_tags": [str(t) for t in data.get("role_tags", [])][:5],
                    "metrics": self._metrics_for_node(node, incoming, outgoing),
                },
                "dataflow_event": {
                    "steps": [str(s) for s in data.get("steps", [])][:6],
                    "mermaid": mermaid,
                },
                "evidence_event": {
                    "items": verified_ev,
                    "rejected_count": rejected,
                },
                "risks_event": {
                    "items": [str(r) for r in data.get("risks", [])][:5],
                    "related_tests": [
                        {"name": t["name"], "file_path": t.get("file_path"), "id": t["id"]}
                        for t in related_tests
                    ],
                },
            }
        except Exception:
            return None

    def _static_fallback_explain(
        self,
        *,
        repo_root: str,
        node: dict[str, Any],
        mode: str,
        persona: str,
        snippet_text: str,
        incoming: list[tuple[dict[str, Any], dict[str, Any]]],
        outgoing: list[tuple[dict[str, Any], dict[str, Any]]],
        related_tests: list[dict[str, Any]],
    ) -> dict[str, Any]:
        meta = node.get("metadata", {})
        kind_cn = {
            "module": "顶层业务模块",
            "file": "源码文件",
            "class": "类组件",
            "interface": "契约接口",
            "enum": "枚举类型",
            "function": "独立函数",
            "method": "类方法",
            "endpoint": "HTTP 接口入口",
            "table": "SQL 数据表",
            "cache": "Redis 缓存/原子锁",
        }.get(node["kind"], node["kind"])

        role_tags: list[str] = [kind_cn]
        if node.get("language"):
            role_tags.append(node["language"].upper())
        if meta.get("http_method") and meta.get("route"):
            role_tags.append(f"{meta['http_method']} {meta['route']}")
        if node.get("is_test"):
            role_tags.append("测试代码")

        lower_snip = snippet_text.lower()
        has_tx = "@transactional" in lower_snip
        has_redis = any(k in lower_snip for k in ("redistemplate", "redislua", "lua", "jedis"))
        if has_tx:
            role_tags.append("事务保护")
        if has_redis:
            role_tags.append("Redis 并发/缓存")

        in_names = [n["name"] for n, _ in incoming[:4]]
        out_code_names = [n["name"] for n, _ in outgoing if n["kind"] not in {"table", "cache"}][:4]
        out_tables = [n["name"] for n, _ in outgoing if n["kind"] == "table"][:4]
        out_caches = [n["name"] for n, _ in outgoing if n["kind"] == "cache"][:3]
        doc_hint = f"源码注释：{meta['docstring']}。" if meta.get("docstring") else ""

        if node["kind"] in {"table", "cache"}:
            writers = [n["name"] for n, e in incoming if e["kind"] == "WRITES"][:4]
            readers = [n["name"] for n, e in incoming if e["kind"] == "READS"][:4]
            summary = (
                f"「{node['name']}」是系统底层的{kind_cn}。"
                f"写入方：{', '.join(writers) or '无直接写入'}；读取方：{', '.join(readers) or '无直接读取'}。"
                f"修改其结构或 Key 命名时，需同步检查所有 {len(incoming)} 个上游读写点。"
            )
        elif node["level"] == "L1_MODULE":
            fc = meta.get("file_count", 0)
            ep_c = meta.get("endpoint_count", 0)
            summary = (
                f"「{node['name']}」是仓库中的顶层业务域模块，包含 {fc} 个源码文件（约 {node['loc']} 行代码"
                f"{f'，暴露 {ep_c} 个接口入口' if ep_c else ''}）。"
                f"有 {len(incoming)} 个上游模块依赖它，它向下调用 {len(outgoing)} 个下游模块。"
            )
        elif persona == "beginner":
            entry_desc = (
                f"当外部请求打到 {meta.get('http_method')} {meta.get('route')} 时会最先进入这里"
                if meta.get("route")
                else (f"它主要被 {', '.join(in_names[:2])} 等上游功能调用" if in_names else "它是当前链路中的起点或独立工具单元")
            )
            action_parts: list[str] = []
            if out_code_names:
                action_parts.append(f"依次交给 {', '.join(out_code_names[:3])} 协作处理")
            if out_caches:
                action_parts.append(f"借助 Redis（{', '.join(out_caches)}）做缓存或并发防重")
            if out_tables:
                action_parts.append(f"最终读写数据库表 {', '.join(out_tables)}")
            if has_tx:
                action_parts.append("并带有数据库事务保护（失败自动回滚）")
            action_desc = "，然后" + "、".join(action_parts) if action_parts else ""
            summary = f"「{node['name']}」是位于 `{node.get('file_path') or node['qualified_name']}` 的{kind_cn}。{entry_desc}{action_desc}。{doc_hint}"
        else:
            caller_part = f"扇入 {len(incoming)}（上游：{', '.join(in_names)}）" if incoming else "静态图中为顶层入口/孤立节点"
            callee_part = f"，下游协作 {', '.join(out_code_names)}" if out_code_names else ""
            data_part = ""
            if out_tables or out_caches:
                data_part = f"；数据面涉及表 [{', '.join(out_tables) or '无'}] / 缓存 [{', '.join(out_caches) or '无'}]"
            route_part = f"（契约 {meta['http_method']} {meta['route']}）" if meta.get("route") else ""
            summary = f"「{node['name']}」位于 `{node.get('file_path') or node['qualified_name']}`，属于{kind_cn}{route_part}。{caller_part}{callee_part}{data_part}。{doc_hint}"

        steps: list[str] = []
        if incoming:
            steps.append(f"上游触发：{', '.join(in_names)} → {node['name']}")
        steps.append(f"核心逻辑：{node['name']}（{node['loc']} 行，入度 {len(incoming)} / 出度 {len(outgoing)}）")
        if out_code_names:
            steps.append(f"业务下游：调用 {', '.join(out_code_names)}")
        if out_tables or out_caches:
            steps.append(f"数据落盘/缓存：{', '.join([*out_caches, *out_tables])}")

        verified_ev, rejected = self._collect_static_evidence(repo_root, node, incoming, outgoing)

        risks: list[str] = []
        if len(incoming) >= 3:
            risks.append(f"高扇入热点：存在 {len(incoming)} 处上游依赖，变更入参/返回结构易引发跨模块回归。")
        if out_tables:
            risks.append(f"数据写入边界：关联数据表 {', '.join(out_tables)}，修改字段或事务逻辑需核对索引与幂等性。")
        if meta.get("route"):
            risks.append(f"对外契约风险：暴露 {meta.get('http_method')} {meta.get('route')}，需保证向后兼容与鉴权。")
        if not related_tests:
            risks.append("测试覆盖缺口：静态图未命中关联测试，建议配置 AI 模型深入审计或补充回归用例。")
        else:
            risks.append(f"回归验证提示：已命中 {len(related_tests)} 个关联测试，改动后请优先执行验证。")

        return {
            "summary_event": {
                "title": "大白话业务摘要（静态引擎）" if persona == "beginner" else "结构化架构摘要（静态确定性）",
                "summary": summary,
                "mode": mode,
                "persona": persona,
                "source": "static_fallback",
                "model": None,
                "role_tags": role_tags,
                "metrics": self._metrics_for_node(node, incoming, outgoing),
            },
            "dataflow_event": {
                "steps": steps,
                "mermaid": self._build_mermaid(node, incoming, outgoing),
            },
            "evidence_event": {
                "items": verified_ev,
                "rejected_count": rejected,
            },
            "risks_event": {
                "items": risks,
                "related_tests": [
                    {"name": t["name"], "file_path": t.get("file_path"), "id": t["id"]}
                    for t in related_tests
                ],
            },
        }

    def _collect_static_evidence(
        self,
        repo_root: str,
        node: dict[str, Any],
        incoming: list[tuple[dict[str, Any], dict[str, Any]]],
        outgoing: list[tuple[dict[str, Any], dict[str, Any]]],
    ) -> tuple[list[dict[str, Any]], int]:
        candidates: list[dict[str, Any]] = []
        if node.get("file_path") and node["level"] != "L1_MODULE" and node["kind"] not in {"table", "cache"}:
            s = node.get("start_line") or 1
            e = node.get("end_line") or s
            candidates.append(
                {
                    "path": node["file_path"],
                    "start_line": s,
                    "end_line": e,
                    "label": f"{node['file_path'].rsplit('/', 1)[-1]}:{s}",
                }
            )
        for neighbor, edge in [*outgoing[:3], *incoming[:2]]:
            if edge.get("evidence_file") and edge.get("evidence_line"):
                el = int(edge["evidence_line"])
                candidates.append(
                    {
                        "path": edge["evidence_file"],
                        "start_line": el,
                        "end_line": el,
                        "label": f"{edge['evidence_file'].rsplit('/', 1)[-1]}:{el}",
                    }
                )
            elif neighbor.get("file_path") and neighbor.get("start_line"):
                nl = int(neighbor["start_line"])
                candidates.append(
                    {
                        "path": neighbor["file_path"],
                        "start_line": nl,
                        "end_line": neighbor.get("end_line") or nl,
                        "label": f"{neighbor['file_path'].rsplit('/', 1)[-1]}:{nl}",
                    }
                )
        return self.verify_evidence_items(repo_root, candidates)

    @staticmethod
    def _metrics_for_node(
        node: dict[str, Any],
        incoming: list[tuple[dict[str, Any], dict[str, Any]]],
        outgoing: list[tuple[dict[str, Any], dict[str, Any]]],
    ) -> dict[str, Any]:
        return {
            "in_degree": len(incoming),
            "out_degree": len(outgoing),
            "loc": node.get("loc", 0),
            "level": node["level"],
            "kind": node["kind"],
            "language": node.get("language"),
        }

    @staticmethod
    def _build_mermaid(
        node: dict[str, Any],
        incoming: list[tuple[dict[str, Any], dict[str, Any]]],
        outgoing: list[tuple[dict[str, Any], dict[str, Any]]],
    ) -> str:
        lines = ["flowchart LR"]
        center_label = node["name"].replace('"', "'")
        lines.append(f'  CENTER["{center_label}"]')
        for idx, (n, e) in enumerate(incoming[:4]):
            lbl = n["name"].replace('"', "'")
            arrow = "-->" if e["confidence"] == "exact" else "-.->"
            lines.append(f'  IN{idx}["{lbl}"] {arrow} CENTER')
        for idx, (n, e) in enumerate(outgoing[:5]):
            lbl = n["name"].replace('"', "'")
            arrow = "-->" if e["confidence"] == "exact" else "-.->"
            lines.append(f'  CENTER {arrow} OUT{idx}["{lbl}"]')
        return "\n".join(lines)
