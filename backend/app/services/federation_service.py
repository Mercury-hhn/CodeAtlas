from __future__ import annotations

import uuid
from collections import defaultdict
from typing import Any

from app.db.repository import AtlasRepository
from app.parser.base import make_stable_id
from app.parser.graph_builder import _normalize_route_template


class FederationService:
    """
    V1.0 Multi-Repo Microservice Federation Engine.
    Stitches 2+ independently indexed repositories into one unified cross-repo architecture map via:
      1) Shared SQL Table names (SHARED_TABLE)
      2) Cross-Repo HTTP API contracts (CROSS_REPO_HTTP: frontend/gateway repo calls backend repo route)
      3) Cross-Repo RPC / Interface names (CROSS_REPO_RPC: Dubbo/Service contract matching)
    """

    def __init__(self, repo: AtlasRepository) -> None:
        self.repo = repo

    def list_workspaces(self) -> list[dict[str, Any]]:
        workspaces = self.repo.list_workspaces()
        all_repos = {r["id"]: r for r in self.repo.list_repos()}
        enriched = []
        for ws in workspaces:
            members = [all_repos[rid] for rid in ws["repo_ids"] if rid in all_repos]
            enriched.append({**ws, "repos": members})
        return enriched

    def create_workspace(self, name: str, repo_ids: list[str], description: str = "") -> dict[str, Any]:
        clean_ids = list(dict.fromkeys(r.strip() for r in repo_ids if r.strip()))
        if len(clean_ids) < 2:
            raise ValueError("联合工作区至少需要选择 2 个已索引的仓库。")
        for rid in clean_ids:
            if not self.repo.get_repo(rid):
                raise KeyError(f"Repository not found: {rid}")
        ws_id = uuid.uuid4().hex[:12]
        ws = self.repo.upsert_workspace(ws_id, name.strip(), clean_ids, description.strip())
        return self.get_federated_graph(ws["id"])

    def delete_workspace(self, workspace_id: str) -> bool:
        return self.repo.delete_workspace(workspace_id)

    def get_federated_graph(self, workspace_id: str) -> dict[str, Any]:
        ws = self.repo.get_workspace(workspace_id)
        if not ws:
            raise KeyError(f"Workspace not found: {workspace_id}")

        repo_metas = [self.repo.get_repo(rid) for rid in ws["repo_ids"]]
        repo_metas = [r for r in repo_metas if r is not None]
        if len(repo_metas) < 2:
            raise ValueError("工作区内有效仓库不足 2 个。")

        nodes: list[dict[str, Any]] = []
        edges: list[dict[str, Any]] = []
        contracts: list[dict[str, Any]] = []

        # Collect per-repo artifacts for cross-repo stitching
        table_to_repos: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]] = defaultdict(list)
        route_to_endpoints: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]] = defaultdict(list)
        interface_to_repos: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]] = defaultdict(list)
        repo_frontend_urls: list[tuple[dict[str, Any], dict[str, Any], str]] = []

        for r in repo_metas:
            rid = r["id"]
            # Add top-level repository anchor node
            nodes.append(
                {
                    "id": f"fed-repo-{rid}",
                    "repo_id": rid,
                    "kind": "repo",
                    "name": r["name"],
                    "subtitle": f"{r['file_count']} 文件 · {r['l1_count']} 模块 · {r['l3_count']} 符号",
                    "languages": list((r.get("languages") or {}).keys()),
                }
            )
            l3 = self.repo.get_nodes_by_level(rid, "L3_SYMBOL")
            l2 = self.repo.get_nodes_by_level(rid, "L2_FILE")
            for n in l3:
                if n["kind"] == "table":
                    table_to_repos[n["name"].lower()].append((r, n))
                elif n["kind"] == "endpoint" and n.get("metadata", {}).get("route"):
                    nr = _normalize_route_template(str(n["metadata"]["route"]))
                    if nr and len(nr) >= 4:
                        route_to_endpoints[nr].append((r, n))
                elif n["kind"] == "interface" and len(n["name"]) >= 6:
                    interface_to_repos[n["name"].lower()].append((r, n))
            for f in l2:
                for d in f.get("metadata", {}).get("dangling_apis") or []:
                    u = _normalize_route_template(str(d.get("url") or ""))
                    if u and len(u) >= 4:
                        repo_frontend_urls.append((r, f, u))

        seen_edges: set[str] = set()

        # 1. Shared SQL Tables across repos
        for tbl_name, owners in table_to_repos.items():
            uniq_repos = {}
            for r, n in owners:
                uniq_repos[r["id"]] = (r, n)
            if len(uniq_repos) < 2:
                continue
            tbl_node_id = make_stable_id("fed-table", workspace_id, tbl_name)
            nodes.append(
                {
                    "id": tbl_node_id,
                    "repo_id": None,
                    "kind": "shared_table",
                    "name": tbl_name,
                    "subtitle": f"跨 {len(uniq_repos)} 个仓库共享 SQL 表",
                    "languages": ["sql"],
                }
            )
            repo_list = list(uniq_repos.values())
            for r, _n in repo_list:
                eid = make_stable_id("fed-e", r["id"], tbl_node_id)
                if eid not in seen_edges:
                    seen_edges.add(eid)
                    edges.append(
                        {
                            "id": eid,
                            "source_id": f"fed-repo-{r['id']}",
                            "target_id": tbl_node_id,
                            "kind": "SHARED_TABLE",
                            "label": tbl_name,
                        }
                    )
            contracts.append(
                {
                    "kind": "SHARED_TABLE",
                    "title": f"共享数据表 `{tbl_name}`",
                    "repos": [r["name"] for r, _ in repo_list],
                    "detail": f"在 {' ⇄ '.join(r['name'] for r, _ in repo_list)} 之间同时出现表 `{tbl_name}` 的读写操作。",
                }
            )

        # 2. Cross-Repo HTTP API Stitching
        for src_r, src_f, norm_u in repo_frontend_urls:
            matched_eps = route_to_endpoints.get(norm_u, [])
            if not matched_eps and norm_u.startswith("/api/"):
                matched_eps = route_to_endpoints.get(norm_u[4:], [])
            for dst_r, ep_n in matched_eps:
                if dst_r["id"] == src_r["id"]:
                    continue
                eid = make_stable_id("fed-http", src_r["id"], dst_r["id"], norm_u)
                if eid not in seen_edges:
                    seen_edges.add(eid)
                    edges.append(
                        {
                            "id": eid,
                            "source_id": f"fed-repo-{src_r['id']}",
                            "target_id": f"fed-repo-{dst_r['id']}",
                            "kind": "CROSS_REPO_HTTP",
                            "label": norm_u,
                        }
                    )
                    contracts.append(
                        {
                            "kind": "CROSS_REPO_HTTP",
                            "title": f"跨仓 HTTP 调用 `{norm_u}`",
                            "repos": [src_r["name"], dst_r["name"]],
                            "detail": f"`{src_r['name']}/{src_f['name']}` 调用 `{dst_r['name']}/{ep_n['name']}`。",
                        }
                    )

        # 3. Cross-Repo Interface / RPC Contract Stitching
        for iface_low, owners in interface_to_repos.items():
            uniq = {r["id"]: (r, n) for r, n in owners}
            if len(uniq) < 2:
                continue
            rlist = list(uniq.values())
            for i in range(len(rlist)):
                for j in range(i + 1, len(rlist)):
                    ra, na = rlist[i]
                    rb, _nb = rlist[j]
                    eid = make_stable_id("fed-rpc", ra["id"], rb["id"], iface_low)
                    if eid not in seen_edges:
                        seen_edges.add(eid)
                        edges.append(
                            {
                                "id": eid,
                                "source_id": f"fed-repo-{ra['id']}",
                                "target_id": f"fed-repo-{rb['id']}",
                                "kind": "CROSS_REPO_RPC",
                                "label": na["name"],
                            }
                        )
                        contracts.append(
                            {
                                "kind": "CROSS_REPO_RPC",
                                "title": f"共享服务契约 `{na['name']}`",
                                "repos": [ra["name"], rb["name"]],
                                "detail": f"两个仓库共享同名契约接口 `{na['name']}`，疑似 RPC/共享 SDK 依赖。",
                            }
                        )

        return {
            "workspace": {**ws, "repos": repo_metas},
            "nodes": nodes,
            "edges": edges,
            "contracts": contracts[:40],
            "stats": {
                "repos_count": len(repo_metas),
                "shared_tables": sum(1 for c in contracts if c["kind"] == "SHARED_TABLE"),
                "cross_http": sum(1 for c in contracts if c["kind"] == "CROSS_REPO_HTTP"),
                "cross_rpc": sum(1 for c in contracts if c["kind"] == "CROSS_REPO_RPC"),
            },
        }
