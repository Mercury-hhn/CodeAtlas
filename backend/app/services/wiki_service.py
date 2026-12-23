from __future__ import annotations

import json
import re
from collections import Counter
from typing import Any

from app.config import settings
from app.db.repository import AtlasRepository
from app.services.audit_service import AuditService
from app.services.data_lineage_service import DataLineageService
from app.services.explain_service import ExplainService
from app.services.graph_service import GraphService
from app.services.settings_service import SettingsService
from app.services.tour_service import TourService

WIKI_CACHE_PREFIX = "wiki-v3"


class WikiService:
    """
    Devin DeepWiki-style Living Architecture Handbook Generator (V0.3).
    Synthesizes:
      1. Executive System Overview & Detected Tech Stack Radar
      2. Subsystem Responsibility Matrix (all L1 modules with key verified file:line entry anchors)
      3. Core Data Model & Top SQL/Redis Entities (with write/read counts)
      4. Key Engineering Mechanisms (Concurrency/Redis, Transactions, Cross-Stack Streaming/HTTP, Auth/Security, AI/RAG)
      5. Top Must-Read Onboarding Files
    Every single citation is strictly validated against disk via ExplainService.verify_evidence_items.
    """

    def __init__(
        self,
        repo: AtlasRepository,
        graph_service: GraphService,
        tour_service: TourService,
        data_lineage_service: DataLineageService,
        audit_service: AuditService,
        explain_service: ExplainService,
        settings_service: SettingsService,
    ) -> None:
        self.repo = repo
        self.graph_service = graph_service
        self.tour_service = tour_service
        self.data_lineage_service = data_lineage_service
        self.audit_service = audit_service
        self.explain_service = explain_service
        self.settings_service = settings_service

    def get_or_build_wiki(self, repo_id: str, force_refresh: bool = False) -> dict[str, Any]:
        repo_meta = self.repo.get_repo(repo_id)
        if not repo_meta:
            raise KeyError(f"Repository not found: {repo_id}")

        llm_cfg = self.settings_service.get_runtime_llm_config()
        mode_tag = f"llm:{llm_cfg.chat_model}" if llm_cfg.is_configured else "static"
        cache_key = f"{WIKI_CACHE_PREFIX}:{repo_id}:{repo_meta.get('indexed_at') or '0'}:{mode_tag}"

        if not force_refresh:
            cached = self.repo.get_ai_cache(cache_key)
            if cached is not None:
                return {**cached, "cached": True}

        wiki = self._build_static_wiki(repo_meta)
        if llm_cfg.is_configured:
            wiki = self._enrich_wiki_with_llm(wiki, llm_cfg)

        self.repo.set_ai_cache(cache_key, repo_id, f"wiki:{repo_id}", wiki)
        return {**wiki, "cached": False}

    def _build_static_wiki(self, repo_meta: dict[str, Any]) -> dict[str, Any]:
        repo_id = repo_meta["id"]
        repo_root = repo_meta["root_path"]
        l1_nodes = self.repo.get_nodes_by_level(repo_id, "L1_MODULE")
        l2_nodes = self.repo.get_nodes_by_level(repo_id, "L2_FILE")
        l3_nodes = self.repo.get_nodes_by_level(repo_id, "L3_SYMBOL")
        all_edges = self.repo.get_all_edges(repo_id, include_heuristic=False)

        l1_nodes.sort(key=lambda n: int(n.get("metadata", {}).get("file_count", 0)), reverse=True)

        # 1. Detect real tech stack signals from annotations, languages, edges, and file paths
        stack_tags: list[str] = []
        langs = repo_meta.get("languages") or {}
        if langs.get("java"):
            stack_tags.append("Java / Spring Boot")
        if any(e["kind"] == "CALLS_RPC" for e in all_edges):
            stack_tags.append("Dubbo RPC")
        if any(n["kind"] == "table" for n in l3_nodes):
            stack_tags.append("MyBatis / SQL 数据层")
        if any(n["kind"] == "cache" for n in l3_nodes):
            stack_tags.append("Redis / Lua 并发缓存")
        if langs.get("vue"):
            stack_tags.append("Vue 3 SFC")
        if langs.get("typescript"):
            stack_tags.append("TypeScript")
        elif langs.get("javascript"):
            stack_tags.append("JavaScript / Vite")
        if langs.get("python"):
            stack_tags.append("Python / FastAPI / 脚本")
        if any("rag" in (n.get("file_path") or "").lower() or "rerank" in n["name"].lower() for n in l3_nodes):
            stack_tags.append("AI / RAG 检索增强")
        if any("sse" in n["name"].lower() or "stream" in n["name"].lower() for n in l3_nodes):
            stack_tags.append("SSE 流式编排")

        # 2. Subsystem matrix (all L1 modules with key entry file)
        l2_by_parent: dict[str, list[dict[str, Any]]] = {}
        for f in l2_nodes:
            if f.get("parent_id"):
                l2_by_parent.setdefault(f["parent_id"], []).append(f)

        subsystems: list[dict[str, Any]] = []
        for mod in l1_nodes:
            mfiles = l2_by_parent.get(mod["id"], [])
            mfiles_sorted = sorted(
                [f for f in mfiles if not f.get("is_test")],
                key=lambda f: (
                    int(f.get("metadata", {}).get("endpoint_count", 0)) * 3
                    + int(f.get("metadata", {}).get("in_degree", 0))
                    + int(f.get("metadata", {}).get("out_degree", 0))
                ),
                reverse=True,
            )
            key_entries = []
            for kf in mfiles_sorted[:3]:
                key_entries.append(
                    {
                        "node_id": kf["id"],
                        "path": kf["file_path"],
                        "start_line": 1,
                        "end_line": min(40, max(1, kf["loc"])),
                        "label": kf["name"],
                    }
                )
            verified_entries, _ = self.explain_service.verify_evidence_items(repo_root, key_entries)
            meta = mod.get("metadata", {})
            ep_c = int(meta.get("endpoint_count", 0))
            fc = int(meta.get("file_count", 0))
            in_d = int(meta.get("in_degree", 0))
            out_d = int(meta.get("out_degree", 0))
            subsystems.append(
                {
                    "id": mod["id"],
                    "name": mod["name"],
                    "language": mod.get("language") or "mix",
                    "file_count": fc,
                    "endpoint_count": ep_c,
                    "loc": mod.get("loc", 0),
                    "in_degree": in_d,
                    "out_degree": out_d,
                    "summary": (
                        f"包含 {fc} 个源码文件（{mod.get('loc', 0):,} 行"
                        f"{f'，暴露 {ep_c} 个 HTTP 接口' if ep_c else ''}）；"
                        f"被 {in_d} 个模块依赖，向下引用 {out_d} 个模块。"
                    ),
                    "key_files": verified_entries,
                }
            )

        # 3. Core data assets summary
        assets_info = self.data_lineage_service.list_data_assets(repo_id)
        top_tables = assets_info["assets"][:12]

        # 4. Detect key engineering mechanisms with real verified citations!
        mechanisms: list[dict[str, Any]] = []
        mech_specs = [
            (
                "concurrency_redis",
                "高并发控制与 Redis / Lua 原子防线",
                "通过 Redis 缓存键、分布式锁或 Lua 预扣减脚本防止并发竞态与超卖。",
                lambda n: any(k in f"{n['name']} {n.get('file_path') or ''}".lower() for k in ("inventoryguard", "prededuct", "redislua", "reconcil", "idempot", "lock")),
            ),
            (
                "ai_rag_stream",
                "AI 编排、RAG 检索重排与流式输出",
                "涵盖提示词编排、向量召回重排、证据溯源绑定及 SSE 流式会话管理。",
                lambda n: any(k in f"{n['name']} {n.get('file_path') or ''}".lower() for k in ("orchestrator", "rerank", "evidencechain", "streamturn", "rag", "guardrail", "healthchat")),
            ),
            (
                "tx_persistence",
                "事务边界与核心数据持久化",
                "标有 @Transactional 或承载核心写库逻辑的业务服务方法，决定数据最终一致性。",
                lambda n: bool(n.get("metadata", {}).get("is_transactional")) and not n.get("is_test"),
            ),
            (
                "auth_security",
                "认证鉴权与访问控制防线",
                "负责用户登录态校验、JWT 签发/黑名单拦截与接口角色权限守卫。",
                lambda n: any(k in f"{n['name']} {n.get('file_path') or ''}".lower() for k in ("authcontroller", "login", "jwt", "security", "permission", "interceptor")) and not n.get("is_test"),
            ),
        ]

        for mid, mtitle, mdesc, pred in mech_specs:
            hits = [n for n in l3_nodes if not n.get("is_test") and n["kind"] not in {"table", "cache"} and pred(n)]
            hits.sort(
                key=lambda n: int(n.get("metadata", {}).get("in_degree", 0)) + int(n.get("metadata", {}).get("out_degree", 0)),
                reverse=True,
            )
            if not hits:
                continue
            raw_cits = [
                {
                    "path": h["file_path"],
                    "start_line": h.get("start_line") or 1,
                    "end_line": min(h.get("end_line") or (h.get("start_line") or 1), (h.get("start_line") or 1) + 25),
                    "label": f"{(h.get('file_path') or '').rsplit('/', 1)[-1]}:{h.get('start_line') or 1} ({h['name'].split('(')[0]})",
                }
                for h in hits[:5]
                if h.get("file_path")
            ]
            verified, _ = self.explain_service.verify_evidence_items(repo_root, raw_cits)
            if verified:
                mechanisms.append(
                    {
                        "id": mid,
                        "title": mtitle,
                        "description": mdesc,
                        "hit_count": len(hits),
                        "citations": verified,
                    }
                )

        # 5. Top 8 Must-Read Onboarding Entry Files
        non_test_files = [f for f in l2_nodes if not f.get("is_test")]
        non_test_files.sort(
            key=lambda f: (
                int(f.get("metadata", {}).get("endpoint_count", 0)) * 4
                + int(f.get("metadata", {}).get("in_degree", 0)) * 2
                + int(f.get("metadata", {}).get("out_degree", 0))
                + (5 if any(k in f["name"].lower() for k in ("orchestrator", "orderserviceimpl", "application", "main", "router")) else 0)
            ),
            reverse=True,
        )
        must_read: list[dict[str, Any]] = []
        for idx, f in enumerate(non_test_files[:8], start=1):
            meta = f.get("metadata", {})
            role = (
                "HTTP 接口入口"
                if int(meta.get("endpoint_count", 0)) > 0
                else "核心业务枢纽"
                if int(meta.get("in_degree", 0)) >= 5
                else "关键模块文件"
            )
            must_read.append(
                {
                    "rank": idx,
                    "node_id": f["id"],
                    "name": f["name"],
                    "path": f["file_path"],
                    "module": meta.get("module_name") or "",
                    "language": f.get("language") or "",
                    "role": role,
                    "loc": f.get("loc", 0),
                    "in_degree": int(meta.get("in_degree", 0)),
                    "out_degree": int(meta.get("out_degree", 0)),
                }
            )

        tours = self.tour_service.get_or_build_tours(repo_id, force_refresh=False)
        audit = self.audit_service.run_or_get_audit(repo_id, force_refresh=False)

        ep_total = sum(1 for n in l3_nodes if n["kind"] == "endpoint")
        calls_api_total = sum(1 for e in all_edges if e["kind"] == "CALLS_API")
        calls_rpc_total = sum(1 for e in all_edges if e["kind"] == "CALLS_RPC")

        overview = (
            f"「{repo_meta['name']}」是一个由 {len(l1_nodes)} 个业务域模块、{repo_meta['file_count']} 个源码文件构成的"
            f" {' / '.join(stack_tags[:4]) or '多语言'} 工程。静态全栈引擎共识别出 {ep_total} 个对外 HTTP 接口、"
            f"{assets_info['tables_count']} 张 SQL 数据表、{assets_info['caches_count']} 个 Redis/Lua 缓存原语"
            f"{f'、{calls_api_total} 条前后端跨栈 HTTP 调用链' if calls_api_total else ''}"
            f"{f'、{calls_rpc_total} 条跨模块 RPC 穿透调用' if calls_rpc_total else ''}。"
            f"当前 Architecture X-Ray 架构健康分为 {audit['health_score']}/100。"
        )

        return {
            "repo_id": repo_id,
            "repo_name": repo_meta["name"],
            "root_path": repo_root,
            "source": "static",
            "model": None,
            "overview": overview,
            "tech_stack": stack_tags,
            "stats": {
                "files": repo_meta["file_count"],
                "modules": len(l1_nodes),
                "symbols": repo_meta["l3_count"],
                "endpoints": ep_total,
                "tables": assets_info["tables_count"],
                "caches": assets_info["caches_count"],
                "calls_api": calls_api_total,
                "calls_rpc": calls_rpc_total,
                "health_score": audit["health_score"],
            },
            "subsystems": subsystems,
            "top_tables": top_tables,
            "mechanisms": mechanisms,
            "must_read_files": must_read,
            "recommended_tours": [
                {"id": t["id"], "title": t["title"], "description": t["description"], "steps_count": len(t["steps"])}
                for t in tours[:5]
            ],
        }

    def _enrich_wiki_with_llm(self, wiki: dict[str, Any], llm_cfg) -> dict[str, Any]:
        try:
            from openai import OpenAI

            compact = {
                "repo_name": wiki["repo_name"],
                "tech_stack": wiki["tech_stack"],
                "stats": wiki["stats"],
                "subsystems": [{"name": s["name"], "files": s["file_count"], "endpoints": s["endpoint_count"]} for s in wiki["subsystems"][:12]],
                "top_tables": [t["name"] for t in wiki["top_tables"][:12]],
                "tours": [t["title"] for t in wiki["recommended_tours"]],
            }
            client = OpenAI(
                api_key=llm_cfg.effective_api_key,
                base_url=llm_cfg.base_url,
                timeout=settings.llm_timeout_seconds,
                max_retries=0,
            )
            resp = client.chat.completions.create(
                model=llm_cfg.chat_model,
                messages=[
                    {"role": "system", "content": "你是资深首席架构师，请基于真实静态拓扑输出精炼中文架构综述 JSON（不要 Markdown 围栏）。"},
                    {
                        "role": "user",
                        "content": (
                            f"项目统计：{json.dumps(compact, ensure_ascii=False)}\n"
                            '返回严格 JSON：{"overview": "3-4句高屋建瓴的中文架构总览（讲清系统定位、分层协作与核心亮点）", '
                            '"subsystem_notes": {"模块名": "一句话业务职责"}}'
                        ),
                    },
                ],
                temperature=0.2,
            )
            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", (resp.choices[0].message.content or "").strip(), flags=re.S)
            data = json.loads(raw)
            if data.get("overview"):
                wiki["overview"] = str(data["overview"]).strip()
            notes = data.get("subsystem_notes") or {}
            for s in wiki["subsystems"]:
                if s["name"] in notes and notes[s["name"]]:
                    s["summary"] = str(notes[s["name"]]).strip()
            wiki["source"] = "llm"
            wiki["model"] = llm_cfg.chat_model
        except Exception:
            pass
        return wiki
