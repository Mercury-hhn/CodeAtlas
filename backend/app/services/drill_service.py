from __future__ import annotations

import json
import re
import uuid
from typing import Any

from app.config import settings
from app.db.repository import AtlasRepository, utc_now_iso
from app.parser.base import make_stable_id
from app.services.settings_service import SettingsService
from app.services.source_service import SourceService
from app.services.tour_service import TourService


class DrillService:
    """
    Source-Anchored 4-Level Interview & Defense Drill Engine (V0.3).
    Generates real 4-round progressive questioning trees grounded in actual file:line code:
      - L1 机制原理 (Architecture & Core Mechanism)
      - L2 异常补偿 (Rollback, Error Handling & Transactions)
      - L3 极端边界 (Concurrency, Timeout & Degraded Fallback)
      - L4 验证收口 (Regression Tests, Reconciliation & Observability)
    Evaluates the user's answer via LLM (when configured) or deterministic source-grounded rubric matcher!
    """

    def __init__(
        self,
        repo: AtlasRepository,
        tour_service: TourService,
        source_service: SourceService,
        settings_service: SettingsService,
    ) -> None:
        self.repo = repo
        self.tour_service = tour_service
        self.source_service = source_service
        self.settings_service = settings_service

    def list_drill_topics(self, repo_id: str) -> dict[str, Any]:
        repo_meta = self.repo.get_repo(repo_id)
        if not repo_meta:
            raise KeyError(f"Repository not found: {repo_id}")

        repo_root = repo_meta["root_path"]
        l3_nodes = self.repo.get_nodes_by_level(repo_id, "L3_SYMBOL")
        tours = self.tour_service.get_or_build_tours(repo_id, force_refresh=False)

        # Discover up to 4 high-value drill anchors (preferring high-complexity / concurrency / AI / core tour methods)
        candidates: list[tuple[float, dict[str, Any], str]] = []
        for n in l3_nodes:
            if n.get("is_test") or n["kind"] not in {"method", "function", "endpoint"}:
                continue
            if not n.get("file_path") or n.get("loc", 0) < 8:
                continue
            fp_low = n["file_path"].lower()
            nm_low = n["name"].lower()
            if any(
                k in fp_low
                for k in ("/mock", "mock.", "/seed", "seed.", "/fixture", "/__tests__", "/scripts/", "/e2e/", ".spec.", ".test.")
            ) or nm_low.startswith(("seed", "installmock", "createmock")):
                continue
            hay = f"{n['name']} {n['qualified_name']} {n['file_path']}".lower()
            score = min(10.0, n.get("loc", 0) / 15.0)
            score += int(n.get("metadata", {}).get("in_degree", 0)) * 1.2
            score += int(n.get("metadata", {}).get("out_degree", 0)) * 1.0
            theme = "核心业务链路深挖"

            if any(k in hay for k in ("prededuct", "inventoryguard", "orderserviceimpl", "reschedule", "reconcil")):
                score += 18.0
                theme = "并发防超卖与数据一致性链路"
            elif any(k in hay for k in ("orchestrator", "streamturn", "rerank", "evidencechain", "healthchat", "guardrail")):
                score += 17.0
                theme = "AI 编排 / RAG 证据链与护栏机制"
            elif any(k in hay for k in ("login", "jwt", "auth", "token")):
                score += 11.0
                theme = "认证鉴权与安全边界机制"
            elif n.get("metadata", {}).get("is_transactional"):
                score += 10.0
                theme = "事务边界与写库一致性链路"

            candidates.append((score, n, theme))

        candidates.sort(key=lambda item: item[0], reverse=True)

        chosen: list[tuple[dict[str, Any], str]] = []
        used_files: set[str] = set()
        for _sc, node, theme in candidates:
            if len(chosen) >= 4:
                break
            fp = node.get("file_path") or ""
            if fp in used_files:
                continue
            used_files.add(fp)
            chosen.append((node, theme))

        # Ensure at least 1 topic from tours if repo is tiny
        if not chosen and tours and tours[0]["steps"]:
            first = tours[0]["steps"][0]
            n = self.repo.get_node(repo_id, first["node_id"])
            if n:
                chosen.append((n, "核心业务主链路深挖"))

        auto_topics = [self._build_topic_tree(repo_id, repo_root, node, theme) for node, theme in chosen]
        custom_topics = self.repo.list_custom_drill_topics(repo_id)
        seen_ids: set[str] = set()
        merged: list[dict[str, Any]] = []
        for t in [*custom_topics, *auto_topics]:
            if t["id"] not in seen_ids:
                seen_ids.add(t["id"])
                merged.append(t)
        return {"repo_id": repo_id, "topics": merged, "total": len(merged)}

    def create_custom_topic(self, repo_id: str, node_id: str) -> dict[str, Any]:
        """Generate & persist an on-demand 4-level deep drill tree for ANY node in the graph."""
        repo_meta = self.repo.get_repo(repo_id)
        if not repo_meta:
            raise KeyError(f"Repository not found: {repo_id}")
        node = self.repo.get_node(repo_id, node_id)
        if not node:
            raise KeyError(f"Node not found: {node_id}")
        # If user selected an L2 file, pick its richest L3 method/endpoint inside that file
        if node["level"] == "L2_FILE" and node.get("file_path"):
            f_nodes = [
                n
                for n in self.repo.get_nodes_by_file(repo_id, node["file_path"])
                if n["level"] == "L3_SYMBOL" and n["kind"] in {"endpoint", "method", "function"}
            ]
            if f_nodes:
                f_nodes.sort(key=lambda x: x.get("loc", 0), reverse=True)
                node = f_nodes[0]
        if not node.get("file_path"):
            raise ValueError("该节点无对应源码文件，无法生成源码级追问。")
        topic = self._build_topic_tree(repo_id, repo_meta["root_path"], node, "自选节点深度拷打")
        topic["is_custom"] = True
        self.repo.save_custom_drill_topic(repo_id, topic)
        return topic

    def get_drill_history(self, repo_id: str) -> dict[str, Any]:
        """Return persisted SQLite drill attempts, best scores per round, mastery radar & weaknesses."""
        if not self.repo.get_repo(repo_id):
            raise KeyError(f"Repository not found: {repo_id}")
        attempts = self.repo.list_drill_attempts(repo_id, limit=100)
        latest_by_key: dict[str, dict[str, Any]] = {}
        for att in attempts:
            k = f"{att['topic_id']}:{att['round_level']}"
            if k not in latest_by_key:
                latest_by_key[k] = {
                    "source": att["source"],
                    "model": att["model"],
                    "passed": att["passed"],
                    "overall_score": att["overall_score"],
                    "dimensions": att["dimensions"],
                    "feedback": att["feedback"],
                    "missing_points": att["missing_points"],
                    "reference_points": "",
                    "follow_up_hint": "",
                    "created_at": att["created_at"],
                }

        weaknesses = [
            {
                "symbol_name": a["symbol_name"],
                "round_level": a["round_level"],
                "overall_score": a["overall_score"],
                "missing_points": a["missing_points"],
                "created_at": a["created_at"],
            }
            for a in attempts
            if not a["passed"] or a["overall_score"] < 75
        ][:10]

        vals = list(latest_by_key.values())
        avg = lambda k: round(sum(v["dimensions"][k] for v in vals) / len(vals)) if vals else 0
        return {
            "repo_id": repo_id,
            "total_attempts": len(attempts),
            "passed_rounds": sum(1 for v in vals if v["passed"]),
            "mastery": {
                "architecture": avg("architecture"),
                "exception_handling": avg("exception_handling"),
                "code_grounding": avg("code_grounding"),
            },
            "latest_evaluations": latest_by_key,
            "weaknesses": weaknesses,
            "recent_attempts": attempts[:20],
        }

    def generate_star_script(self, repo_id: str, topic_id: str | None = None) -> dict[str, Any]:
        """Generate a source-grounded STAR defense speech & 3 resume bullet highlights."""
        repo_meta = self.repo.get_repo(repo_id)
        if not repo_meta:
            raise KeyError(f"Repository not found: {repo_id}")

        topics_resp = self.list_drill_topics(repo_id)
        topics = topics_resp["topics"]
        chosen = next((t for t in topics if topic_id and t["id"] == topic_id), topics[0] if topics else None)
        if not chosen:
            raise ValueError("当前仓库暂无可用于生成答辩讲稿的核心节点。")

        fp = chosen["file_path"]
        s_ln = chosen["start_line"]
        e_ln = chosen["end_line"]
        fname = fp.rsplit("/", 1)[-1]
        sym = chosen["symbol_name"]

        code_slice = ""
        try:
            fd = self.source_service.read_file(repo_meta["root_path"], fp, start_line=s_ln, end_line=min(e_ln, s_ln + 45), context_lines=2)
            code_slice = "\n".join(f"{ln['line']}: {ln['text']}" for ln in fd["lines"][:40])
        except Exception:
            pass

        history = self.get_drill_history(repo_id)
        passed_cnt = history["passed_rounds"]

        llm_cfg = self.settings_service.get_runtime_llm_config()
        if llm_cfg.is_configured and code_slice:
            try:
                from openai import OpenAI

                client = OpenAI(
                    api_key=llm_cfg.effective_api_key,
                    base_url=llm_cfg.base_url,
                    timeout=min(20.0, settings.llm_timeout_seconds),
                    max_retries=0,
                )
                resp = client.chat.completions.create(
                    model=llm_cfg.chat_model,
                    messages=[
                        {"role": "system", "content": "你是资深架构面试辅导官，输出严格 JSON（不含 Markdown 围栏），绝不编造代码里不存在的类名或行号。"},
                        {
                            "role": "user",
                            "content": (
                                f"项目：{repo_meta['name']}\n核心亮点：{chosen['title']}（锚定 `{fp}:L{s_ln}-L{e_ln}`）\n"
                                f"真实源码切片：\n{code_slice[:3000]}\n\n"
                                '返回严格 JSON：{"markdown": "完整 STAR 法则中文答辩讲稿（含 S背景 / T挑战 / A基于真实行号的架构实现与异常兜底 / R量化验证与收口）", '
                                '"resume_bullets": ["简历亮点1（带具体技术机制）", "简历亮点2", "简历亮点3"]}'
                            ),
                        },
                    ],
                    temperature=0.25,
                )
                raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", (resp.choices[0].message.content or "").strip(), flags=re.S)
                data = json.loads(raw)
                if data.get("markdown"):
                    return {
                        "topic_id": chosen["id"],
                        "title": chosen["title"],
                        "source": "llm",
                        "model": llm_cfg.chat_model,
                        "markdown": str(data["markdown"]).strip(),
                        "resume_bullets": [str(b) for b in data.get("resume_bullets", [])][:4],
                    }
            except Exception:
                pass

        # Deterministic source-grounded STAR defense script fallback
        r1, r2, r3, r4 = chosen["rounds"]
        md = "\n".join(
            [
                f"# STAR 项目架构答辩讲稿 · {chosen['title']}",
                "",
                f"> 锚定仓库：`{repo_meta['name']}` · 源码证据：`{fp}:L{s_ln}–L{e_ln}`（已完成 {passed_cnt} 轮源码拷打通关）",
                "",
                "## S · Situation（业务背景与痛点）",
                f"在「{repo_meta['name']}」核心链路中，`{sym}` 承担关键请求编排与状态一致性守卫职责。在高并发请求或外部依赖波动时，若缺少明确的分层边界、并发隔离与异常回滚机制，极易引发脏写、重复执行或级联故障。",
                "",
                "## T · Task（架构目标与约束）",
                "在不破坏既有对外契约的前提下，确保：1）入口校验与核心业务逻辑清晰解耦；2）异常抛出或超时具备可预测的回滚/降级路径；3）关键变更可被回归测试与对账任务量化验证。",
                "",
                "## A · Action（基于源码行号的落地实现）",
                f"- **机制与分层（`{fname}:L{r1['anchor_start']}`）**：{r1['reference_points']}",
                f"- **异常回滚补偿（`{fname}:L{r2['anchor_start']}`）**：{r2['reference_points']}",
                f"- **并发与极端边界（`{fname}:L{r3['anchor_start']}`）**：{r3['reference_points']}",
                "",
                "## R · Result（验证与量化收口）",
                f"- **可验证断言（`{fname}:L{r4['anchor_start']}`）**：{r4['reference_points']}",
            ]
        )
        bullets = [
            f"主导设计并实现「{repo_meta['name']}」核心链路 `{sym}`（`{fname}:L{s_ln}`），通过分层解耦将入口校验、业务编排与底层存储清晰隔离。",
            f"针对异常与并发边界在 `{fname}:L{r2['anchor_start']}` 落地异常捕获、状态回滚与防重兜底机制，保障核心数据最终一致性。",
            f"构建针对 `{sym}` 主路径与异常注入场景的回归测试与对账校验闭环，显著降低线上回归风险。",
        ]
        return {
            "topic_id": chosen["id"],
            "title": chosen["title"],
            "source": "static_fallback",
            "model": None,
            "markdown": md,
            "resume_bullets": bullets,
        }

    def _build_topic_tree(
        self,
        repo_id: str,
        repo_root: str,
        node: dict[str, Any],
        theme: str,
    ) -> dict[str, Any]:
        fp = node["file_path"]
        s_line = node.get("start_line") or 1
        e_line = min(node.get("end_line") or s_line, s_line + 45)
        fname = fp.rsplit("/", 1)[-1]

        # Inspect real code lines to anchor specific catch/if/redis/sql lines!
        snippet_lines: list[dict[str, Any]] = []
        catch_line = s_line
        guard_line = s_line
        has_redis = False
        has_tx = bool(node.get("metadata", {}).get("is_transactional"))
        try:
            fd = self.source_service.read_file(repo_root, fp, start_line=s_line, end_line=e_line, context_lines=2)
            snippet_lines = fd["lines"]
            for ln in snippet_lines:
                txt = ln["text"].lower()
                if "catch" in txt or "except" in txt or "rollback" in txt:
                    catch_line = ln["line"]
                if "redis" in txt or "lua" in txt or "jedis" in txt:
                    has_redis = True
                if "if (" in txt or "throw new" in txt or "raise " in txt:
                    if guard_line == s_line:
                        guard_line = ln["line"]
        except Exception:
            pass

        edges = self.repo.get_edges_for_node(repo_id, node["id"], include_heuristic=False)
        neighbor_ids = {e["source_id"] if e["target_id"] == node["id"] else e["target_id"] for e in edges}
        nb_map = {n["id"]: n for n in self.repo.get_nodes_by_ids(repo_id, neighbor_ids)}
        callees = [nb_map[e["target_id"]]["name"] for e in edges if e["source_id"] == node["id"] and e["target_id"] in nb_map][:4]
        callers = [nb_map[e["source_id"]]["name"] for e in edges if e["target_id"] == node["id"] and e["source_id"] in nb_map][:3]

        callee_str = "、".join(callees) or "下游协作组件"
        caller_str = "、".join(callers) or "上游入口接口"

        rounds = [
            {
                "level": 1,
                "stage": "L1 机制原理",
                "title": f"{node['name'].split('(')[0]} 的核心职责与架构边界",
                "anchor_file": fp,
                "anchor_start": s_line,
                "anchor_end": min(e_line, s_line + 18),
                "question": (
                    f"请结合 `{fname}:L{s_line}` 说清楚：`{node['name']}` 在整个架构中承担什么核心职责？"
                    f"它由 `{caller_str}` 触发后，为什么要拆给 `{callee_str}` 来协作，而不是把逻辑全堆在一个方法里？"
                ),
                "reference_points": (
                    f"1) 准确指出 `{node['name']}` 的输入边界与上游触发方（{caller_str}）；"
                    f"2) 说清向下编排 `{callee_str}` 的职责分层与解耦意图；"
                    f"3) {'说明借助 Redis/Lua 进行并发隔离的设计原因。' if has_redis else '说明接口契约稳定与可单测性收益。'}"
                ),
                "rubric_keywords": [node["name"].split("(")[0].lower(), *(c.split("(")[0].lower() for c in callees[:2]), "职责", "解耦", "边界", "调用"],
            },
            {
                "level": 2,
                "stage": "L2 异常补偿",
                "title": "写操作失败或中途异常时如何回滚？",
                "anchor_file": fp,
                "anchor_start": catch_line,
                "anchor_end": min(e_line, catch_line + 14),
                "question": (
                    f"盯住 `{fname}:L{catch_line}`：假设前置步骤已经成功，但在调用 `{callees[0] if callees else '下游存储'}` 时突然抛出异常或网络超时——"
                    f"{'Redis 预扣状态与数据库事务分别会发生什么？如何避免脏数据或状态残留？' if has_redis else '事务边界与异常捕获如何保证不会留下半成品脏状态？'}"
                ),
                "reference_points": (
                    f"1) {'明确区分 Redis 补偿回滚与数据库事务回滚（@Transactional）的执行先后；' if has_redis or has_tx else '明确指出异常捕获点与幂等/回滚补偿动作；'}"
                    "2) 说明最坏情况是“短暂少卖/保守拒绝”还是“脏写/超卖”，并给出最终一致性收口方案。"
                ),
                "rubric_keywords": ["回滚", "异常", "事务", "补偿", "超时", "一致", "幂等", "catch", "rollback", "transactional"],
            },
            {
                "level": 3,
                "stage": "L3 极端边界",
                "title": "高并发竞态、重复提交与依赖降级策略",
                "anchor_file": fp,
                "anchor_start": guard_line,
                "anchor_end": min(e_line, guard_line + 14),
                "question": (
                    f"看 `{fname}:L{guard_line}`：如果同一用户 1 秒内并发连点 5 次，或者外部依赖（{'Redis / 模型接口' if has_redis else '下游服务 / 数据库'}）短暂不可用，"
                    "这段代码目前怎么兜底？还有哪些边界漏洞可以进一步加固？"
                ),
                "reference_points": (
                    "1) 说明幂等键 / 唯一约束 / 条件更新（乐观锁）如何防重复提交与并发竞态；"
                    "2) 说明依赖不可用时的快速失败（Fail-Fast）或数据库兜底降级路径，避免线程池打满雪崩。"
                ),
                "rubric_keywords": ["并发", "幂等", "降级", "锁", "乐观锁", "超时", "限流", "熔断", "重试", "兜底"],
            },
            {
                "level": 4,
                "stage": "L4 验证收口",
                "title": "如何量化证明你的改动能扛住线上流量？",
                "anchor_file": fp,
                "anchor_start": s_line,
                "anchor_end": min(e_line, s_line + 16),
                "question": (
                    f"如果现在要重构 `{node['name']}`，你会设计哪几条核心回归用例或并发压测断言，"
                    "来向面试官/评审人量化证明重构后没有引入回归与一致性漂移？"
                ),
                "reference_points": (
                    "1) 正常主路径契约测试 + 异常注入测试（模拟下游抛错/超时触发回滚）；"
                    "2) 高并发压测断言（0 超卖、0 重复记录、缓存与数据库余量核对一致）及可观测日志指标。"
                ),
                "rubric_keywords": ["测试", "压测", "断言", "回归", "对账", "监控", "日志", "qps", "超卖", "覆盖"],
            },
        ]

        return {
            "id": make_stable_id(repo_id, "drill-topic", node["id"]),
            "node_id": node["id"],
            "title": f"{theme} · {node['name'].split('(')[0]}",
            "symbol_name": node["name"],
            "qualified_name": node["qualified_name"],
            "file_path": fp,
            "start_line": s_line,
            "end_line": e_line,
            "rounds": rounds,
        }

    def evaluate_answer(
        self,
        repo_id: str,
        *,
        topic_id: str,
        round_level: int,
        user_answer: str,
    ) -> dict[str, Any]:
        topics_resp = self.list_drill_topics(repo_id)
        topic = next((t for t in topics_resp["topics"] if t["id"] == topic_id), None)
        if not topic:
            raise KeyError(f"Drill topic not found: {topic_id}")
        rnd = next((r for r in topic["rounds"] if r["level"] == round_level), None)
        if not rnd:
            raise KeyError(f"Drill round {round_level} not found")

        repo_meta = self.repo.get_repo(repo_id)
        code_slice = ""
        if repo_meta:
            try:
                fd = self.source_service.read_file(
                    repo_meta["root_path"],
                    rnd["anchor_file"],
                    start_line=rnd["anchor_start"],
                    end_line=rnd["anchor_end"],
                    context_lines=4,
                )
                code_slice = "\n".join(f"{ln['line']}: {ln['text']}" for ln in fd["lines"][:35])
            except Exception:
                pass

        llm_cfg = self.settings_service.get_runtime_llm_config()
        result: dict[str, Any] | None = None
        if llm_cfg.is_configured:
            result = self._try_llm_evaluate(rnd, user_answer, code_slice, llm_cfg)
        if result is None:
            result = self._deterministic_evaluate(rnd, user_answer)

        # Persist attempt to SQLite for weakness tracking & mastery growth!
        attempt_id = uuid.uuid4().hex[:14]
        self.repo.save_drill_attempt(
            {
                "id": attempt_id,
                "repo_id": repo_id,
                "topic_id": topic["id"],
                "node_id": topic["node_id"],
                "symbol_name": topic["symbol_name"],
                "round_level": round_level,
                "user_answer": user_answer,
                "overall_score": result["overall_score"],
                "passed": result["passed"],
                "dimensions": result["dimensions"],
                "feedback": result["feedback"],
                "missing_points": result["missing_points"],
                "source": result["source"],
                "model": result.get("model"),
                "created_at": utc_now_iso(),
            }
        )
        return {**result, "attempt_id": attempt_id}

    def _try_llm_evaluate(self, rnd: dict[str, Any], user_answer: str, code_slice: str, llm_cfg) -> dict[str, Any] | None:
        try:
            from openai import OpenAI

            prompt = (
                "你是严苛但友善的资深技术面试官，请对照真实源码检验候选人的回答是否准确、有无逻辑漏洞。\n"
                f"题目（{rnd['stage']}）：{rnd['question']}\n"
                f"参考要点：{rnd['reference_points']}\n"
                f"真实锚定源码（{rnd['anchor_file']}）：\n{code_slice[:3200]}\n\n"
                f"候选人回答：{user_answer}\n\n"
                "严格返回 JSON：\n"
                "{\n"
                '  "passed": true,\n'
                '  "overall_score": 85,\n'
                '  "dimensions": {"architecture": 88, "exception_handling": 82, "code_grounding": 85},\n'
                '  "feedback": "2-3句精准点评（肯定说对的源码细节，直指遗漏点）",\n'
                '  "missing_points": ["遗漏要点1", "遗漏要点2"],\n'
                '  "follow_up_hint": "下一层可继续深挖的思考提示"\n'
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
                    {"role": "system", "content": "输出严格 JSON，不要包含 Markdown 围栏。"},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.2,
            )
            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", (resp.choices[0].message.content or "").strip(), flags=re.S)
            data = json.loads(raw)
            dims = data.get("dimensions") or {}
            return {
                "source": "llm",
                "model": llm_cfg.chat_model,
                "passed": bool(data.get("passed", int(data.get("overall_score", 0)) >= 65)),
                "overall_score": max(0, min(100, int(data.get("overall_score", 75)))),
                "dimensions": {
                    "architecture": max(0, min(100, int(dims.get("architecture", 75)))),
                    "exception_handling": max(0, min(100, int(dims.get("exception_handling", 75)))),
                    "code_grounding": max(0, min(100, int(dims.get("code_grounding", 75)))),
                },
                "feedback": str(data.get("feedback", "")).strip(),
                "missing_points": [str(x) for x in data.get("missing_points", [])][:4],
                "reference_points": rnd["reference_points"],
                "follow_up_hint": str(data.get("follow_up_hint", "")).strip(),
            }
        except Exception:
            return None

    @staticmethod
    def _deterministic_evaluate(rnd: dict[str, Any], user_answer: str) -> dict[str, Any]:
        ans = user_answer.strip()
        ans_low = ans.lower()
        keywords: list[str] = rnd.get("rubric_keywords", [])
        hits = [kw for kw in keywords if kw and kw in ans_low]
        coverage = len(hits) / max(1, min(4, len(keywords)))
        length_bonus = min(20, len(ans) // 6)
        base = int(min(92, 35 + coverage * 45 + length_bonus))
        if len(ans) < 12:
            base = min(base, 45)

        arch_score = min(96, base + (6 if any(k in ans_low for k in ("分层", "职责", "解耦", "上游", "下游", "接口")) else -4))
        exc_score = min(96, base + (8 if any(k in ans_low for k in ("回滚", "异常", "事务", "超时", "兜底", "幂等", "锁")) else -6))
        code_score = min(96, base + (8 if any(k in ans_low for k in (rnd["anchor_file"].rsplit("/", 1)[-1].lower(), "行", "方法", "lua", "redis", "sql")) else -3))
        overall = int(round((arch_score + exc_score + code_score) / 3))
        passed = overall >= 62

        missing: list[str] = []
        if exc_score < 70:
            missing.append("建议补充异常抛出或网络超时时的状态回滚 / 幂等兜底策略。")
        if code_score < 70:
            missing.append(f"建议结合 `{rnd['anchor_file']}:L{rnd['anchor_start']}` 具体方法名与调用链举证。")
        if not missing and not passed:
            missing.append("回答偏简略，建议展开核心设计取舍与边界场景。")

        feedback = (
            f"【静态评分 {overall} 分 · {'通过，已解锁下一层' if passed else '建议补充要点后再试'}】"
            f"命中核心关键词 {len(hits)} 项（{', '.join(hits[:4]) or '暂无直接命中'}）。"
            "提示：右上角配置 AI 模型后可升级为真考官逐行深度点评。"
        )
        return {
            "source": "static_fallback",
            "model": None,
            "passed": passed,
            "overall_score": overall,
            "dimensions": {
                "architecture": max(20, arch_score),
                "exception_handling": max(20, exc_score),
                "code_grounding": max(20, code_score),
            },
            "feedback": feedback,
            "missing_points": missing,
            "reference_points": rnd["reference_points"],
            "follow_up_hint": "对比右侧锚定源码行与参考要点，准备进入下一层追问。",
        }
