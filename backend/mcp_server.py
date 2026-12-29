r"""
CodeAtlas Local MCP Server v0.4 (stdio JSON-RPC 2.0).
Exposes CodeAtlas's full-stack architecture graph, Git Commit Architecture Diff,
Churn x Fan-in Evolution Hotspots, Data Table Lineage, API Contracts,
and X-Ray Refactoring Fix Prompts directly to Codex, Cursor, Claude Code, and any MCP client.

Run via:
  /path/to/CodeAtlas/backend/.venv/bin/python /path/to/CodeAtlas/backend/mcp_server.py
  (Windows: backend\.venv\Scripts\python.exe backend\mcp_server.py)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import settings  # noqa: E402
from app.db.repository import AtlasRepository  # noqa: E402
from app.services.audit_service import AuditService  # noqa: E402
from app.services.data_lineage_service import DataLineageService  # noqa: E402
from app.services.git_evolution_service import GitEvolutionService  # noqa: E402
from app.services.git_impact_service import GitImpactService  # noqa: E402
from app.services.graph_service import GraphService  # noqa: E402
from app.services.impact_service import ImpactService  # noqa: E402
from app.services.source_service import SourceService  # noqa: E402


TOOLS_SPEC: list[dict[str, Any]] = [
    {
        "name": "atlas_list_repos",
        "description": "List all locally indexed CodeAtlas repositories with L1/L2/L3 counts and languages.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "atlas_get_call_chain",
        "description": "Get exact cross-stack L3 upstream callers, downstream callees, HTTP API links, SQL/Redis data nodes, and exception/guard branches for a symbol.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo": {"type": "string", "description": "Repository ID or name substring"},
                "symbol": {"type": "string", "description": "Symbol name or qualified name to search"},
                "depth": {"type": "integer", "default": 2},
            },
            "required": ["repo", "symbol"],
        },
    },
    {
        "name": "atlas_git_diff_impact",
        "description": "Analyze the exact blast radius of local Git changes (uncommitted working_tree, staged, or head_prev) including impacted APIs, frontend pages, SQL tables, and required regression test commands.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo": {"type": "string", "description": "Repository ID or name substring"},
                "diff_target": {
                    "type": "string",
                    "enum": ["working_tree", "staged", "head_prev"],
                    "default": "working_tree",
                },
            },
            "required": ["repo"],
        },
    },
    {
        "name": "atlas_compare_commits",
        "description": "Compare two Git commits/refs (or base vs WORKING_TREE) at the AST & dependency graph level, returning added/removed symbols, API breaking changes, new coupling edges, and PR Architecture Gate verdict (PASS/WARN/BLOCK).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo": {"type": "string", "description": "Repository ID or name substring"},
                "base": {"type": "string", "description": "Base Git commit/ref (e.g. HEAD~1 or commit hash)"},
                "head": {"type": "string", "default": "HEAD", "description": "Head Git commit/ref or WORKING_TREE"},
            },
            "required": ["repo", "base"],
        },
    },
    {
        "name": "atlas_git_hotspots",
        "description": "Compute Git evolution Churn x Architectural Fan-in hotspots over recent commit history to surface high-churn, high-coupling fragile files.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo": {"type": "string", "description": "Repository ID or name substring"},
                "days": {"type": "integer", "default": 180},
            },
            "required": ["repo"],
        },
    },
    {
        "name": "atlas_get_table_lineage",
        "description": "Trace full-stack data lineage for a SQL table or Redis cache key: upstream write APIs -> writers -> table/cache -> readers -> read APIs.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo": {"type": "string", "description": "Repository ID or name substring"},
                "table_name": {"type": "string", "description": "SQL table name or Redis key substring (optional; defaults to hottest asset)"},
            },
            "required": ["repo"],
        },
    },
    {
        "name": "atlas_find_api_contract",
        "description": "Find bidirectional frontend-to-backend HTTP API contracts matching a route path or keyword.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo": {"type": "string", "description": "Repository ID or name substring"},
                "route_or_keyword": {"type": "string", "description": "Route fragment or endpoint keyword"},
            },
            "required": ["repo", "route_or_keyword"],
        },
    },
    {
        "name": "atlas_architecture_audit",
        "description": "Run zero-false-positive Architecture X-Ray audit (circular dependencies, layer violations, untested write APIs, fragile hotspots, dangling frontend APIs).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo": {"type": "string", "description": "Repository ID or name substring"},
            },
            "required": ["repo"],
        },
    },
    {
        "name": "atlas_get_xray_fix_prompt",
        "description": "Generate a ready-to-execute refactoring fix task with exact code slices and dependency graph for an Architecture X-Ray finding.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo": {"type": "string", "description": "Repository ID or name substring"},
                "finding_id": {"type": "string", "description": "Audit finding ID (optional; defaults to top high-severity finding)"},
            },
            "required": ["repo"],
        },
    },
]


class CodeAtlasMcpBackend:
    def __init__(self, db_path: Path | str | None = None) -> None:
        self.repo = AtlasRepository(
            db_path or settings.resolved_db_path,
            init_schema_if_missing_only=True,
        )
        self.source_service = SourceService()
        self.graph_service = GraphService(self.repo)
        self.impact_service = ImpactService(self.repo, self.graph_service)
        self.git_impact_service = GitImpactService(self.repo, self.graph_service, self.impact_service)
        self.git_evolution_service = GitEvolutionService(self.repo, self.graph_service)
        self.data_lineage_service = DataLineageService(self.repo, self.graph_service)
        self.audit_service = AuditService(self.repo, self.graph_service, self.source_service)

    def _resolve_repo_id(self, repo_ref: str) -> str:
        repos = self.repo.list_repos()
        ref_low = repo_ref.strip().lower()
        for r in repos:
            if r["id"].lower() == ref_low:
                return r["id"]
        for r in repos:
            if ref_low in r["name"].lower() or ref_low in r["root_path"].lower():
                return r["id"]
        raise KeyError(f"Repository not found matching '{repo_ref}'. Available: {[r['name'] for r in repos]}")

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if name == "atlas_list_repos":
            return {"repos": self.repo.list_repos()}

        if name == "atlas_get_call_chain":
            repo_id = self._resolve_repo_id(str(arguments["repo"]))
            sym_query = str(arguments["symbol"])
            depth = int(arguments.get("depth", 2))
            hits = self.repo.search_nodes(repo_id, sym_query, limit=15)
            l3_hits = [h for h in hits if h["level"] == "L3_SYMBOL"]
            if not l3_hits:
                return {"error": f"No L3 symbol matching '{sym_query}'", "candidates": [h["name"] for h in hits[:5]]}
            target = next((h for h in l3_hits if h["kind"] in {"endpoint", "method", "function"}), l3_hits[0])
            graph = self.graph_service.get_graph(repo_id, level="L3", focus_id=target["id"], depth=depth)
            return {
                "focus": target,
                "breadcrumbs": graph["breadcrumbs"],
                "nodes": [
                    {
                        "id": n["id"],
                        "name": n["name"],
                        "kind": n["kind"],
                        "file_path": n.get("file_path"),
                        "start_line": n.get("start_line"),
                        "route": n.get("metadata", {}).get("route"),
                        "error_branches": n.get("metadata", {}).get("error_branches", []),
                    }
                    for n in graph["nodes"]
                ],
                "edges": graph["edges"],
            }

        if name == "atlas_git_diff_impact":
            repo_id = self._resolve_repo_id(str(arguments["repo"]))
            diff_target = str(arguments.get("diff_target", "working_tree"))
            return self.git_impact_service.analyze_git_diff(repo_id, target=diff_target)

        if name == "atlas_compare_commits":
            repo_id = self._resolve_repo_id(str(arguments["repo"]))
            base = str(arguments["base"])
            head = str(arguments.get("head", "HEAD"))
            return self.git_evolution_service.compare_commits(repo_id, base_ref=base, head_ref=head)

        if name == "atlas_git_hotspots":
            repo_id = self._resolve_repo_id(str(arguments["repo"]))
            days = int(arguments.get("days", 180))
            return self.git_evolution_service.get_git_hotspots(repo_id, days=days)

        if name == "atlas_get_table_lineage":
            repo_id = self._resolve_repo_id(str(arguments["repo"]))
            table_query = str(arguments.get("table_name") or "").strip().lower()
            assets = self.data_lineage_service.list_data_assets(repo_id)["assets"]
            if not assets:
                return {"error": "No SQL tables or Redis assets indexed in this repository."}
            chosen = assets[0]
            if table_query:
                match = next((a for a in assets if table_query in a["name"].lower()), None)
                if match:
                    chosen = match
            return self.data_lineage_service.get_table_lineage(repo_id, table_id=chosen["id"])

        if name == "atlas_find_api_contract":
            repo_id = self._resolve_repo_id(str(arguments["repo"]))
            kw = str(arguments["route_or_keyword"]).strip().lower()
            l3_nodes = self.repo.get_nodes_by_level(repo_id, "L3_SYMBOL")
            g = self.graph_service.get_nx_graph(repo_id)
            contracts: list[dict[str, Any]] = []
            for n in l3_nodes:
                if n["kind"] != "endpoint":
                    continue
                route = str(n.get("metadata", {}).get("route") or "")
                if kw in route.lower() or kw in n["name"].lower():
                    callers = []
                    if n["id"] in g:
                        for pred in g.predecessors(n["id"]):
                            ed = g.edges[pred, n["id"]]
                            if ed.get("kind") == "CALLS_API":
                                pn = g.nodes[pred]
                                callers.append(
                                    {
                                        "caller": pn.get("name"),
                                        "file_path": ed.get("evidence_file") or pn.get("file_path"),
                                        "line": ed.get("evidence_line") or pn.get("start_line"),
                                    }
                                )
                    contracts.append(
                        {
                            "endpoint": n["name"],
                            "http_method": n.get("metadata", {}).get("http_method"),
                            "route": route,
                            "backend_file": f"{n.get('file_path')}:{n.get('start_line')}",
                            "frontend_callers": callers,
                        }
                    )
            return {"query": kw, "total": len(contracts), "contracts": contracts[:25]}

        if name == "atlas_architecture_audit":
            repo_id = self._resolve_repo_id(str(arguments["repo"]))
            return self.audit_service.run_or_get_audit(repo_id, force_refresh=False)

        if name == "atlas_get_xray_fix_prompt":
            repo_id = self._resolve_repo_id(str(arguments["repo"]))
            audit = self.audit_service.run_or_get_audit(repo_id, force_refresh=False)
            findings = audit.get("findings") or []
            if not findings:
                return {"message": "Architecture X-Ray found 0 issues for this repository."}
            fid = str(arguments.get("finding_id") or "").strip() or findings[0]["id"]
            return self.audit_service.generate_fix_prompt(repo_id, fid)

        raise ValueError(f"Unknown MCP tool: {name}")

    def handle_jsonrpc(self, req: dict[str, Any]) -> dict[str, Any] | None:
        method = req.get("method")
        req_id = req.get("id")

        if method == "notifications/initialized":
            return None

        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "codeatlas-mcp", "version": "0.4.0"},
                },
            }

        if method == "tools/list":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"tools": TOOLS_SPEC},
            }

        if method == "tools/call":
            params = req.get("params") or {}
            tool_name = str(params.get("name", ""))
            args = params.get("arguments") or {}
            try:
                data = self.call_tool(tool_name, args)
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False, indent=2)}],
                        "isError": False,
                    },
                }
            except Exception as exc:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": f"Error: {exc}"}],
                        "isError": True,
                    },
                }

        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }


def run_stdio_server(
    db_path: Path | str | None = None,
    *,
    in_stream: Any = None,
    out_stream: Any = None,
) -> None:
    reader = in_stream if in_stream is not None else sys.stdin
    writer = out_stream if out_stream is not None else sys.stdout
    backend = CodeAtlasMcpBackend(db_path=db_path)
    for raw_line in reader:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            resp = backend.handle_jsonrpc(req)
            if resp is not None:
                writer.write(json.dumps(resp, ensure_ascii=False) + "\n")
                writer.flush()
        except Exception as exc:
            err_resp = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            writer.write(json.dumps(err_resp, ensure_ascii=False) + "\n")
            writer.flush()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="CodeAtlas MCP stdio server")
    parser.add_argument("--db-path", default=None, help="Override SQLite database path")
    parsed_args = parser.parse_args()
    run_stdio_server(db_path=parsed_args.db_path)
