from __future__ import annotations

import json
import re
from typing import Any

from app.config import settings
from app.db.repository import AtlasRepository
from app.services.settings_service import RuntimeLlmConfig, SettingsService
from app.services.source_service import SourceService

PROMPT_VERSION = "annotate-v2"


class AnnotateService:
    """
    Read-only virtual Chinese inline annotations overlay (V0.2).
    - Strictly never modifies user source files on disk.
    - Dynamically reads hot-reloadable LLM settings via SettingsService (fast_model routing).
    - Supports `persona` (beginner / engineer) and `force_refresh` (cache bypass).
    - Enriched AST + call-graph + SQL/Redis semantic fallback when offline.
    """

    def __init__(
        self,
        repo: AtlasRepository,
        source_service: SourceService,
        settings_service: SettingsService,
    ) -> None:
        self.repo = repo
        self.source_service = source_service
        self.settings_service = settings_service

    def annotate(
        self,
        repo_id: str,
        path: str,
        start_line: int | None = None,
        end_line: int | None = None,
        node_id: str | None = None,
        persona: str = "engineer",
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        repo_meta = self.repo.get_repo(repo_id)
        if not repo_meta:
            raise KeyError(f"Repository not found: {repo_id}")

        file_data = self.source_service.read_file(
            repo_meta["root_path"],
            path,
            start_line=start_line,
            end_line=end_line,
            context_lines=30,
        )
        norm_path = file_data["path"]
        win_start, win_end = file_data["window"]
        sha = file_data["content_sha256"]
        llm_cfg = self.settings_service.get_runtime_llm_config()
        mode_tag = f"llm:{llm_cfg.fast_model}" if llm_cfg.is_configured else "offline"
        cache_key = f"{PROMPT_VERSION}:{repo_id}:{norm_path}:{win_start}:{win_end}:{sha}:{persona}:{mode_tag}"

        if not force_refresh:
            cached_payload = self.repo.get_ai_cache(cache_key)
            if cached_payload is not None:
                return {
                    "path": norm_path,
                    "source": cached_payload.get("source", "ast_fallback"),
                    "model": cached_payload.get("model"),
                    "persona": persona,
                    "cached": True,
                    "annotations": cached_payload.get("annotations", []),
                }

        annotations: list[dict[str, Any]] | None = None
        source_mode = "ast_fallback"
        used_model: str | None = None

        if llm_cfg.is_configured:
            llm_items = self._try_llm_annotate(file_data, norm_path, persona, llm_cfg)
            if llm_items:
                annotations = llm_items
                source_mode = "llm"
                used_model = llm_cfg.fast_model

        if not annotations:
            annotations = self._ast_callgraph_fallback(repo_id, file_data, persona)
            source_mode = "ast_fallback"

        payload = {
            "source": source_mode,
            "model": used_model,
            "annotations": annotations,
        }
        self.repo.set_ai_cache(
            cache_key=cache_key,
            repo_id=repo_id,
            node_id=node_id or norm_path,
            payload=payload,
        )

        return {
            "path": norm_path,
            "source": source_mode,
            "model": used_model,
            "persona": persona,
            "cached": False,
            "annotations": annotations,
        }

    def _try_llm_annotate(
        self,
        file_data: dict[str, Any],
        norm_path: str,
        persona: str,
        llm_cfg: RuntimeLlmConfig,
    ) -> list[dict[str, Any]] | None:
        try:
            from openai import OpenAI
        except Exception:
            return None

        win_start, win_end = file_data["window"]
        total_lines = file_data["total_lines"]
        numbered_code = "\n".join(
            f"{item['line']}: {item['text']}" for item in file_data["lines"][:140]
        )

        tone_guide = (
            "目标读者是刚接手项目的新手：请用通俗大白话解释这行代码在解决什么业务问题、为什么不能省略。"
            if persona == "beginner"
            else "目标读者是资深工程师：聚焦并发锁、事务边界、异常补偿、数据一致性与契约风险，拒绝复述语法。"
        )

        prompt = (
            f"你是资深架构师。{tone_guide}\n"
            "请只为下面代码中真正关键的逻辑行（核心方法头、锁/事务、关键下游调用、写库、防线校验）"
            "生成 4 到 10 条高信息密度中文虚拟行内注释（忽略无意义的 getter/setter/import）。\n"
            f"文件路径：{norm_path}（语言：{file_data['language']}，有效行号范围：{win_start}-{win_end}）。\n"
            '严格返回 JSON 对象：{"annotations": [{"line": 行号整数, "text": "不超过42字的中文注释", "kind": "symbol|call|guard|data|return"}]}。\n'
            "严禁编造范围之外的行号。\n\n"
            f"```text\n{numbered_code}\n```"
        )

        try:
            client = OpenAI(
                api_key=llm_cfg.effective_api_key,
                base_url=llm_cfg.base_url,
                timeout=settings.llm_timeout_seconds,
            )
            resp = client.chat.completions.create(
                model=llm_cfg.fast_model,
                messages=[
                    {"role": "system", "content": "输出严格 JSON，不要包含 Markdown 代码围栏。"},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.2,
            )
            raw = (resp.choices[0].message.content or "").strip()
            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.S)
            data = json.loads(raw)
            items = data.get("annotations", [])
            validated: list[dict[str, Any]] = []
            seen_lines: set[int] = set()
            for item in items:
                if not isinstance(item, dict):
                    continue
                line_no = item.get("line")
                text = str(item.get("text", "")).strip()
                kind = str(item.get("kind", "summary")).strip() or "summary"
                if (
                    isinstance(line_no, int)
                    and win_start <= line_no <= min(win_end, total_lines)
                    and text
                    and line_no not in seen_lines
                ):
                    seen_lines.add(line_no)
                    validated.append({"line": line_no, "text": text[:90], "kind": kind})
            validated.sort(key=lambda x: x["line"])
            return validated[:12] if validated else None
        except Exception:
            return None

    def _ast_callgraph_fallback(
        self,
        repo_id: str,
        file_data: dict[str, Any],
        persona: str,
    ) -> list[dict[str, Any]]:
        norm_path = file_data["path"]
        win_start, win_end = file_data["window"]
        lines_list = file_data["lines"]
        line_text_map = {item["line"]: item["text"] for item in lines_list}

        file_nodes = self.repo.get_nodes_by_file(repo_id, norm_path)
        l3_nodes = [n for n in file_nodes if n["level"] == "L3_SYMBOL"]
        file_edges = self.repo.get_edges_by_evidence_file(repo_id, norm_path, include_heuristic=False)

        referenced_ids: set[str] = set()
        for e in file_edges:
            referenced_ids.add(e["source_id"])
            referenced_ids.add(e["target_id"])
        for sym in l3_nodes:
            for e in self.repo.get_edges_for_node(repo_id, sym["id"], include_heuristic=False):
                referenced_ids.add(e["source_id"])
                referenced_ids.add(e["target_id"])
        node_lookup = {n["id"]: n for n in self.repo.get_nodes_by_ids(repo_id, referenced_ids)}

        annotations_by_line: dict[int, dict[str, Any]] = {}

        # 1. Semantic symbol-level annotations (skip trivial getters/setters)
        for sym in l3_nodes:
            s_line = sym.get("start_line")
            if not s_line or not (win_start <= s_line <= win_end):
                continue
            name = sym["name"]
            if sym["kind"] == "method" and sym["loc"] <= 4 and (
                name.startswith("get") or name.startswith("set") or name.startswith("is")
            ):
                continue

            meta = sym.get("metadata", {})
            edges = self.repo.get_edges_for_node(repo_id, sym["id"], include_heuristic=False)
            callers = list(
                dict.fromkeys(
                    node_lookup[e["source_id"]]["name"]
                    for e in edges
                    if e["target_id"] == sym["id"] and e["source_id"] in node_lookup
                )
            )
            callees = list(
                dict.fromkeys(
                    node_lookup[e["target_id"]]["name"]
                    for e in edges
                    if e["source_id"] == sym["id"]
                    and e["target_id"] in node_lookup
                    and node_lookup[e["target_id"]]["kind"] not in {"table", "cache"}
                )
            )
            tables = list(
                dict.fromkeys(
                    node_lookup[e["target_id"]]["name"]
                    for e in edges
                    if e["source_id"] == sym["id"]
                    and e["target_id"] in node_lookup
                    and node_lookup[e["target_id"]]["kind"] == "table"
                )
            )
            caches = list(
                dict.fromkeys(
                    node_lookup[e["target_id"]]["name"]
                    for e in edges
                    if e["source_id"] == sym["id"]
                    and e["target_id"] in node_lookup
                    and node_lookup[e["target_id"]]["kind"] == "cache"
                )
            )
            anns_str = " ".join(meta.get("annotations", []))
            is_tx = "@Transactional" in anns_str

            kind = sym["kind"]
            if kind == "endpoint":
                http_m = meta.get("http_method") or "HTTP"
                route = meta.get("route") or ""
                if persona == "beginner":
                    text = f"对外窗口 [{http_m} {route}]：前端请求会先到这里，再交给 {', '.join(callees[:2]) or '内部逻辑'} 处理"
                else:
                    text = f"HTTP 契约入口 [{http_m} {route}]：下游编排 {', '.join(callees[:2]) or '内部处理'}（入参 {meta.get('param_count', 0)} 项）"
                annotations_by_line[s_line] = {"line": s_line, "text": text, "kind": "endpoint"}
            elif kind in {"class", "interface", "enum"}:
                role_label = {"class": "核心业务类", "interface": "服务契约接口", "enum": "状态枚举"}[kind]
                text = f"{role_label} {name}（{sym['loc']} 行）" + (
                    f"，对外承接 {len(callers)} 处引用" if callers else ""
                )
                annotations_by_line[s_line] = {"line": s_line, "text": text, "kind": "symbol"}
            else:
                if sym.get("is_test"):
                    text = f"回归验证用例：校验 {', '.join(callees[:2]) or name} 的核心行为与边界"
                else:
                    hints: list[str] = []
                    if is_tx:
                        hints.append("开启数据库事务保护")
                    if caches:
                        hints.append(f"操作缓存/锁 {', '.join(caches[:2])}")
                    if tables:
                        hints.append(f"读写数据表 {', '.join(tables[:2])}")
                    if callees:
                        hints.append(f"串联 {', '.join(callees[:2])}")
                    if callers:
                        hints.append(
                            f"被 {callers[0]} 等 {len(callers)} 处调用"
                            if persona == "beginner"
                            else f"扇入 {len(callers)}（{callers[0]} 等）"
                        )
                    summary_body = "；".join(hints) if hints else f"处理核心子流程（{sym['loc']} 行）"
                    prefix = f"核心步骤 {name}：" if persona == "beginner" else f"{name}："
                    text = prefix + summary_body
                annotations_by_line[s_line] = {"line": s_line, "text": text, "kind": "symbol"}

        # 2. Cross-stack / Data-layer / Call-site evidence annotations
        for e in file_edges:
            ev_line = e.get("evidence_line")
            if not ev_line or not (win_start <= ev_line <= win_end) or ev_line in annotations_by_line:
                continue
            target = node_lookup.get(e["target_id"])
            if not target or e["kind"] == "IMPORTS":
                continue
            if e["kind"] == "CALLS_API":
                text = f"跨栈 HTTP 请求 → 后端接口 {target['name']}（{target.get('metadata', {}).get('route') or ''}）"
                annotations_by_line[ev_line] = {"line": ev_line, "text": text, "kind": "call"}
            elif e["kind"] in {"READS", "WRITES"}:
                op = "写入" if e["kind"] == "WRITES" else "读取"
                tlabel = "缓存/锁" if target["kind"] == "cache" else "数据表"
                text = f"数据面{op}：{tlabel} `{target['name']}`"
                annotations_by_line[ev_line] = {"line": ev_line, "text": text, "kind": "data"}
            else:
                target_file = (target.get("file_path") or "").rsplit("/", 1)[-1]
                loc_hint = f" ({target_file}:{target['start_line']})" if target_file and target.get("start_line") else ""
                conf_label = "精确" if e["confidence"] == "exact" else "推断"
                text = f"委托调用 {target['name']}{loc_hint} [{conf_label}]"
                annotations_by_line[ev_line] = {"line": ev_line, "text": text, "kind": "call"}

        # 3. High-signal semantic pattern detectors (Transaction / Redis / Lock / Guard / Rollback)
        for item in lines_list:
            if len(annotations_by_line) >= 10:
                break
            lno = item["line"]
            if lno in annotations_by_line:
                continue
            stripped = item["text"].strip()
            if not stripped or stripped.startswith(("//", "#", "/*", "*", "import ", "package ", "from ")):
                continue
            lower = stripped.lower()
            if "@transactional" in lower:
                annotations_by_line[lno] = {
                    "line": lno,
                    "text": "事务边界：保证方法内多步数据库写操作要么全成功要么整体回滚",
                    "kind": "data",
                }
            elif any(tok in lower for tok in ("redislua", "redistemplate", "execute(", "tryprededuct", "lock")):
                if any(k in lower for k in ("redis", "lua", "lock", "deduct", "idempot")):
                    annotations_by_line[lno] = {
                        "line": lno,
                        "text": "并发防线：借助 Redis 原子操作/锁防止并发竞态与超卖",
                        "kind": "guard",
                    }
            elif re.search(r"\b(throw\s+new|raise\s+)\b", stripped):
                annotations_by_line[lno] = {
                    "line": lno,
                    "text": "失败拦截：前置条件不满足时立即中止并向上游返回异常",
                    "kind": "guard",
                }
            elif re.match(r"^(catch|except)\b", stripped):
                annotations_by_line[lno] = {
                    "line": lno,
                    "text": "异常补偿兜底：捕获执行失败，防止状态残留或资源泄漏",
                    "kind": "guard",
                }

        if not annotations_by_line and lines_list:
            first_non_empty = next((i["line"] for i in lines_list if i["text"].strip()), lines_list[0]["line"])
            annotations_by_line[first_non_empty] = {
                "line": first_non_empty,
                "text": f"源码文件 {norm_path.rsplit('/', 1)[-1]}（{file_data['language']}，共 {file_data['total_lines']} 行）",
                "kind": "summary",
            }

        result = [annotations_by_line[k] for k in sorted(annotations_by_line.keys())]
        return [a for a in result if a["line"] in line_text_map][:12]
