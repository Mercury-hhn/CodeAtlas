from __future__ import annotations

from typing import Any

from app.db.repository import AtlasRepository
from app.services.audit_service import AuditService
from app.services.git_impact_service import GitImpactService
from app.services.graph_service import GraphService
from app.services.source_service import SourceService


class ExportService:
    """
    Exports high-density, Graph-Grounded engineering deliverables:
      - `agent_md`       : Copy-ready context packet for Codex / Cursor / Claude Code
      - `architecture_md`: Clean repo-level ARCHITECTURE.md overview
      - `mermaid`        : Flowchart / Sequence Mermaid source
    """

    def __init__(
        self,
        repo: AtlasRepository,
        graph_service: GraphService,
        source_service: SourceService,
        git_impact_service: GitImpactService,
        audit_service: AuditService,
    ) -> None:
        self.repo = repo
        self.graph_service = graph_service
        self.source_service = source_service
        self.git_impact_service = git_impact_service
        self.audit_service = audit_service

    def export_context(
        self,
        repo_id: str,
        *,
        mode: str = "subgraph",
        node_ids: list[str] | None = None,
        fmt: str = "agent_md",
        title: str | None = None,
        git_target: str | None = None,
    ) -> dict[str, Any]:
        repo_meta = self.repo.get_repo(repo_id)
        if not repo_meta:
            raise KeyError(f"Repository not found: {repo_id}")

        if fmt == "architecture_md":
            md = self._build_architecture_md(repo_meta)
            return {
                "format": "architecture_md",
                "filename": f"ARCHITECTURE_{repo_meta['name']}.md",
                "content": md,
                "char_count": len(md),
                "estimated_tokens": max(1, len(md) // 4),
            }

        nodes = self.repo.get_nodes_by_ids(repo_id, node_ids or [])
        if mode == "git_diff" and not nodes:
            git_res = self.git_impact_service.analyze_git_diff(repo_id, target=git_target or "working_tree")
            nodes = self.repo.get_nodes_by_ids(repo_id, [n["id"] for n in git_res["impacted_nodes"]])

        if not nodes:
            # Default to L1 overview nodes
            nodes = self.repo.get_nodes_by_level(repo_id, "L1_MODULE")[:12]

        g = self.graph_service.get_nx_graph(repo_id)
        id_set = {n["id"] for n in nodes}
        edges: list[dict[str, Any]] = []
        for u in id_set:
            if u not in g:
                continue
            for v in g.successors(u):
                if v in id_set:
                    ed = g.edges[u, v]
                    if ed.get("confidence") != "heuristic":
                        edges.append(
                            {
                                "source_id": u,
                                "target_id": v,
                                "kind": ed.get("kind", "CALLS"),
                                "confidence": ed.get("confidence", "exact"),
                                "evidence_file": ed.get("evidence_file"),
                                "evidence_line": ed.get("evidence_line"),
                            }
                        )

        if fmt == "mermaid":
            mermaid = self._build_mermaid(nodes, edges)
            return {
                "format": "mermaid",
                "filename": "codeatlas_flow.mmd",
                "content": mermaid,
                "char_count": len(mermaid),
                "estimated_tokens": max(1, len(mermaid) // 4),
            }

        md = self._build_agent_context_md(repo_meta, mode, title, nodes, edges)
        return {
            "format": "agent_md",
            "filename": "codeatlas_agent_context.md",
            "content": md,
            "char_count": len(md),
            "estimated_tokens": max(1, len(md) // 4),
        }

    def _build_agent_context_md(
        self,
        repo_meta: dict[str, Any],
        mode: str,
        title: str | None,
        nodes: list[dict[str, Any]],
        edges: list[dict[str, Any]],
    ) -> str:
        node_by_id = {n["id"]: n for n in nodes}
        lines: list[str] = [
            f"# CodeAtlas Agent Context Pack — {title or repo_meta['name']}",
            "",
            f"- **Repository**: `{repo_meta['root_path']}`",
            f"- **Scope Mode**: `{mode}` ({len(nodes)} nodes, {len(edges)} verified static edges)",
            "- **Instruction for Coding Agent**: Rely strictly on the verified file paths, line ranges, cross-stack routes, and SQL/Redis dependencies below. Do not break upstream callers or skip listed regression tests.",
            "",
            "## 1. Dependency Topology",
            "```mermaid",
            self._build_mermaid(nodes, edges),
            "```",
            "",
        ]

        endpoints = [n for n in nodes if n["kind"] == "endpoint"]
        if endpoints:
            lines.append("## 2. Exposed API Contracts")
            for ep in endpoints:
                meta = ep.get("metadata", {})
                lines.append(
                    f"- `{meta.get('http_method') or 'ANY'} {meta.get('route') or ep['name']}` -> `{ep.get('file_path')}:{ep.get('start_line')}`"
                )
            lines.append("")

        data_nodes = [n for n in nodes if n["kind"] in {"table", "cache"}]
        if data_nodes:
            lines.append("## 3. Data & Cache Touchpoints (SQL / Redis)")
            for dn in data_nodes:
                kind_tag = "SQL TABLE" if dn["kind"] == "table" else "REDIS/LUA"
                lines.append(f"- **[{kind_tag}]** `{dn['name']}`")
            lines.append("")

        if edges:
            lines.append("## 4. Verified Call & Evidence Edges")
            for e in edges[:30]:
                s = node_by_id.get(e["source_id"])
                t = node_by_id.get(e["target_id"])
                if not s or not t:
                    continue
                ev = f" (`{e['evidence_file']}:{e['evidence_line']}`)" if e.get("evidence_file") else ""
                lines.append(f"- `{s['name']}` --[{e['kind']} / {e['confidence']}]--> `{t['name']}`{ev}")
            lines.append("")

        lines.append("## 5. Anchored Source Slices")
        root_path = repo_meta["root_path"]
        included_files = 0
        for n in nodes:
            if included_files >= 6:
                break
            fp = n.get("file_path")
            if not fp or n["level"] == "L1_MODULE" or n["kind"] in {"table", "cache"}:
                continue
            s_line = n.get("start_line") or 1
            e_line = min(n.get("end_line") or s_line, s_line + 35)
            try:
                fd = self.source_service.read_file(root_path, fp, start_line=s_line, end_line=e_line, context_lines=2)
                code_block = "\n".join(f"{ln['line']:4d} | {ln['text']}" for ln in fd["lines"][:38])
                lines.append(f"### `{n['qualified_name']}` (`{fp}:L{s_line}-L{e_line}`)")
                lines.append(f"```{fd['language']}")
                lines.append(code_block)
                lines.append("```")
                lines.append("")
                included_files += 1
            except Exception:
                continue

        tests = [n for n in nodes if n.get("is_test")]
        if tests:
            lines.append("## 6. Required Regression Tests")
            for t in tests[:8]:
                lines.append(f"- `{t.get('file_path') or t['name']}`")
            lines.append("")

        return "\n".join(lines).strip() + "\n"

    def _build_architecture_md(self, repo_meta: dict[str, Any]) -> str:
        repo_id = repo_meta["id"]
        l1 = self.graph_service.get_graph(repo_id, level="L1", include_heuristic=False)
        audit = self.audit_service.run_or_get_audit(repo_id, force_refresh=False)
        l3_nodes = self.repo.get_nodes_by_level(repo_id, "L3_SYMBOL")
        tables = sorted({n["name"] for n in l3_nodes if n["kind"] == "table"})
        caches = sorted({n["name"] for n in l3_nodes if n["kind"] == "cache"})
        endpoints = [n for n in l3_nodes if n["kind"] == "endpoint"]

        lines = [
            f"# ARCHITECTURE — {repo_meta['name']}",
            "",
            f"> 自动生成自 CodeAtlas V0.2 静态全栈图谱引擎（根目录：`{repo_meta['root_path']}`）",
            "",
            "## 1. 仓库规模与健康分",
            f"- 源码文件数：**{repo_meta['file_count']}**（语言分布：`{repo_meta['languages']}`）",
            f"- 拓扑规模：**{repo_meta['l1_count']}** 个 L1 业务模块 / **{repo_meta['l3_count']}** 个 L3 符号 / **{repo_meta['edge_count']}** 条依赖边",
            f"- 暴露 HTTP 接口：**{len(endpoints)}** 个 · SQL 数据表：**{len(tables)}** 张 · Redis/Lua 节点：**{len(caches)}** 个",
            f"- Architecture X-Ray 健康分：**{audit['health_score']} / 100**（高危 {audit['severity_counts']['high']} / 中危 {audit['severity_counts']['medium']} / 低危 {audit['severity_counts']['low']}）",
            "",
            "## 2. 顶层模块架构图（L1）",
            "```mermaid",
            self._build_mermaid(l1["nodes"], l1["edges"]),
            "```",
            "",
            "## 3. 模块清单",
            "| 模块 | 主语言 | 文件数 | 接口数 | 代码行数 |",
            "| --- | --- | ---: | ---: | ---: |",
        ]
        for m in l1["nodes"]:
            meta = m.get("metadata", {})
            lines.append(
                f"| `{m['name']}` | {m.get('language') or '-'} | {meta.get('file_count', 0)} | {meta.get('endpoint_count', 0)} | {m.get('loc', 0)} |"
            )

        if tables:
            lines.extend(["", "## 4. 核心数据表清单", ", ".join(f"`{t}`" for t in tables[:40])])

        if audit["findings"]:
            lines.extend(["", "## 5. 架构体检重点发现（Top 10）"])
            for f in audit["findings"][:10]:
                lines.append(f"- **[{f['severity'].upper()} / {f['category']}]** {f['title']} — {f['summary']}")

        return "\n".join(lines).strip() + "\n"

    @staticmethod
    def _build_mermaid(nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> str:
        lines = ["flowchart LR"]
        id_alias = {n["id"]: f"N{idx}" for idx, n in enumerate(nodes)}
        for n in nodes:
            alias = id_alias[n["id"]]
            label = n["name"].replace('"', "'")
            if n["kind"] == "table":
                lines.append(f'  {alias}[("{label}")]')
            elif n["kind"] == "cache":
                lines.append(f'  {alias}[/"{label}"/]')
            else:
                lines.append(f'  {alias}["{label}"]')
        for e in edges[:45]:
            s = id_alias.get(e["source_id"])
            t = id_alias.get(e["target_id"])
            if not s or not t:
                continue
            ek = e.get("kind", "CALLS")
            if e.get("confidence") == "exact":
                lines.append(f"  {s} -->|{ek}| {t}")
            else:
                lines.append(f"  {s} -.->|{ek}| {t}")
        return "\n".join(lines)
