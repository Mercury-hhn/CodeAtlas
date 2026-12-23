from __future__ import annotations

from collections import deque
from typing import Any
import networkx as nx

from app.db.repository import AtlasRepository


class GraphService:
    """Hierarchical L1 / L2 / L3 graph queries with breadcrumbs and in-memory NetworkX cache."""

    def __init__(self, repo: AtlasRepository) -> None:
        self.repo = repo
        self._nx_cache: dict[str, nx.DiGraph] = {}

    def put_nx_graph(self, repo_id: str, graph: nx.DiGraph) -> None:
        self._nx_cache[repo_id] = graph

    def invalidate_cache(self, repo_id: str) -> None:
        self._nx_cache.pop(repo_id, None)

    def get_nx_graph(self, repo_id: str) -> nx.DiGraph:
        cached = self._nx_cache.get(repo_id)
        if cached is not None:
            return cached
        g = nx.DiGraph()
        for n in self.repo.get_all_nodes(repo_id):
            g.add_node(n["id"], **n)
        for e in self.repo.get_all_edges(repo_id, include_heuristic=True):
            g.add_edge(e["source_id"], e["target_id"], **e)
        self._nx_cache[repo_id] = g
        return g

    def get_graph(
        self,
        repo_id: str,
        level: str = "L1",
        focus_id: str | None = None,
        depth: int = 2,
        include_heuristic: bool = False,
        include_tests: bool = False,
    ) -> dict[str, Any]:
        repo_meta = self.repo.get_repo(repo_id)
        if not repo_meta:
            raise KeyError(f"Repository not found: {repo_id}")

        norm_level = level.upper()
        if norm_level in {"L1", "L1_MODULE"}:
            return self._query_l1(repo_meta, include_heuristic)
        if norm_level in {"L2", "L2_FILE"}:
            return self._query_l2(repo_meta, focus_id, include_heuristic)
        if norm_level in {"L3", "L3_SYMBOL"}:
            return self._query_l3(repo_meta, focus_id, depth, include_heuristic, include_tests)
        raise ValueError(f"Unsupported graph level: {level}")

    def _query_l1(self, repo_meta: dict[str, Any], include_heuristic: bool) -> dict[str, Any]:
        repo_id = repo_meta["id"]
        nodes = self.repo.get_nodes_by_level(repo_id, "L1_MODULE")
        all_edges = self.repo.get_edges_by_level(repo_id, "L1_MODULE", include_heuristic=include_heuristic)
        nodes.sort(key=lambda n: n.get("metadata", {}).get("file_count", 0), reverse=True)

        # Backbone edge convergence: keep architectural diagram crisp (max ~26 strongest edges)
        edges = self._prune_backbone_edges(all_edges, max_edges=26, per_node_out=2, per_node_in=2)
        return {
            "level": "L1",
            "focus_id": None,
            "breadcrumbs": [
                {"level": "L1", "id": None, "label": repo_meta["name"]},
            ],
            "nodes": nodes,
            "edges": edges,
            "stats": {
                "node_count": len(nodes),
                "edge_count": len(edges),
                "total_edges": len(all_edges),
            },
        }

    @staticmethod
    def _prune_backbone_edges(
        edges: list[dict[str, Any]],
        max_edges: int = 28,
        per_node_out: int = 2,
        per_node_in: int = 2,
    ) -> list[dict[str, Any]]:
        if len(edges) <= max_edges:
            return edges
        conf_score = {"exact": 3, "inferred": 2, "heuristic": 1}
        ranked = sorted(
            edges,
            key=lambda e: (conf_score.get(e["confidence"], 1), e.get("weight", 1)),
            reverse=True,
        )
        out_cnt: dict[str, int] = {}
        in_cnt: dict[str, int] = {}
        kept: list[dict[str, Any]] = []
        for e in ranked:
            s, t = e["source_id"], e["target_id"]
            if out_cnt.get(s, 0) < per_node_out and in_cnt.get(t, 0) < per_node_in:
                kept.append(e)
                out_cnt[s] = out_cnt.get(s, 0) + 1
                in_cnt[t] = in_cnt.get(t, 0) + 1
                if len(kept) >= max_edges:
                    break
        return kept

    def _query_l2(
        self,
        repo_meta: dict[str, Any],
        focus_id: str | None,
        include_heuristic: bool,
    ) -> dict[str, Any]:
        repo_id = repo_meta["id"]
        module_node: dict[str, Any] | None = None

        if focus_id:
            candidate = self.repo.get_node(repo_id, focus_id)
            if candidate:
                if candidate["level"] == "L1_MODULE":
                    module_node = candidate
                elif candidate["level"] == "L2_FILE" and candidate.get("parent_id"):
                    module_node = self.repo.get_node(repo_id, candidate["parent_id"])
                elif candidate["level"] == "L3_SYMBOL":
                    mod_id = candidate.get("metadata", {}).get("module_id")
                    if mod_id:
                        module_node = self.repo.get_node(repo_id, mod_id)

        if module_node is None:
            l1_nodes = self.repo.get_nodes_by_level(repo_id, "L1_MODULE")
            if not l1_nodes:
                return {
                    "level": "L2",
                    "focus_id": None,
                    "breadcrumbs": [{"level": "L1", "id": None, "label": repo_meta["name"]}],
                    "nodes": [],
                    "edges": [],
                    "stats": {"node_count": 0, "edge_count": 0},
                }
            l1_nodes.sort(key=lambda n: n.get("metadata", {}).get("file_count", 0), reverse=True)
            module_node = l1_nodes[0]

        internal_files = self.repo.get_child_nodes(repo_id, module_node["id"], level="L2_FILE")
        # Cap giant modules to top 48 most-connected files so React Flow stays crisp & fast
        if len(internal_files) > 48:
            internal_files.sort(
                key=lambda n: (
                    n.get("metadata", {}).get("in_degree", 0)
                    + n.get("metadata", {}).get("out_degree", 0),
                    n.get("metadata", {}).get("endpoint_count", 0),
                    n.get("loc", 0),
                ),
                reverse=True,
            )
            internal_files = internal_files[:48]

        internal_ids = {n["id"] for n in internal_files}
        all_l2_edges = self.repo.get_edges_by_level(repo_id, "L2_FILE", include_heuristic=include_heuristic)

        internal_edges: list[dict[str, Any]] = []
        external_touch_count: dict[str, int] = {}
        cross_edges: list[dict[str, Any]] = []

        for e in all_l2_edges:
            s_in = e["source_id"] in internal_ids
            t_in = e["target_id"] in internal_ids
            if s_in and t_in:
                internal_edges.append(e)
            elif s_in and not t_in:
                external_touch_count[e["target_id"]] = external_touch_count.get(e["target_id"], 0) + e["weight"]
                cross_edges.append(e)
            elif t_in and not s_in:
                external_touch_count[e["source_id"]] = external_touch_count.get(e["source_id"], 0) + e["weight"]
                cross_edges.append(e)

        # Include top 8 external cross-module dependency files (marked is_external=True)
        top_ext_ids = {
            nid
            for nid, _ in sorted(external_touch_count.items(), key=lambda kv: kv[1], reverse=True)[:8]
        }
        ext_nodes = self.repo.get_nodes_by_ids(repo_id, top_ext_ids)
        for en in ext_nodes:
            en["metadata"] = {**en.get("metadata", {}), "is_external": True}

        kept_edges = internal_edges + [
            e
            for e in cross_edges
            if (e["source_id"] in internal_ids and e["target_id"] in top_ext_ids)
            or (e["target_id"] in internal_ids and e["source_id"] in top_ext_ids)
        ]
        pruned_edges = self._prune_backbone_edges(kept_edges, max_edges=56, per_node_out=3, per_node_in=3)

        return {
            "level": "L2",
            "focus_id": module_node["id"],
            "breadcrumbs": [
                {"level": "L1", "id": None, "label": repo_meta["name"]},
                {"level": "L2", "id": module_node["id"], "label": module_node["name"]},
            ],
            "nodes": [*internal_files, *ext_nodes],
            "edges": pruned_edges,
            "stats": {
                "node_count": len(internal_files) + len(ext_nodes),
                "internal_count": len(internal_files),
                "external_count": len(ext_nodes),
                "edge_count": len(pruned_edges),
                "total_edges": len(kept_edges),
            },
        }

    def _query_l3(
        self,
        repo_meta: dict[str, Any],
        focus_id: str | None,
        depth: int,
        include_heuristic: bool,
        include_tests: bool = False,
    ) -> dict[str, Any]:
        repo_id = repo_meta["id"]
        depth = max(1, min(depth, 3))
        g = self.get_nx_graph(repo_id)

        focus_node: dict[str, Any] | None = self.repo.get_node(repo_id, focus_id) if focus_id else None
        seed_ids: list[str] = []

        if focus_node is None:
            # Default to highest-connected non-test L3 symbol
            l3_nodes = self.repo.get_nodes_by_level(repo_id, "L3_SYMBOL")
            if not l3_nodes:
                return {
                    "level": "L3",
                    "focus_id": None,
                    "breadcrumbs": [{"level": "L1", "id": None, "label": repo_meta["name"]}],
                    "nodes": [],
                    "edges": [],
                    "stats": {"node_count": 0, "edge_count": 0},
                }
            l3_nodes.sort(
                key=lambda n: (
                    0 if n.get("is_test") else 1,
                    1 if n["kind"] == "endpoint" else 0,
                    n.get("metadata", {}).get("in_degree", 0)
                    + n.get("metadata", {}).get("out_degree", 0),
                ),
                reverse=True,
            )
            focus_node = l3_nodes[0]
            seed_ids = [focus_node["id"]]
        elif focus_node["level"] == "L2_FILE":
            children = self.repo.get_child_nodes(repo_id, focus_node["id"], level="L3_SYMBOL")
            if children:
                # Prefer methods/functions/endpoints over container classes when seeding call chains
                callable_children = [c for c in children if c["kind"] in {"endpoint", "method", "function"}]
                pool = callable_children or children
                pool.sort(
                    key=lambda n: n.get("metadata", {}).get("in_degree", 0)
                    + n.get("metadata", {}).get("out_degree", 0),
                    reverse=True,
                )
                seed_ids = [c["id"] for c in pool[:6]]
                focus_node = pool[0]
            else:
                seed_ids = [focus_node["id"]]
        elif focus_node["level"] == "L1_MODULE":
            # Pick top connected symbol in this module
            l2_children = self.repo.get_child_nodes(repo_id, focus_node["id"], level="L2_FILE")
            candidates: list[dict[str, Any]] = []
            for f in l2_children[:30]:
                candidates.extend(self.repo.get_child_nodes(repo_id, f["id"], level="L3_SYMBOL"))
            if candidates:
                candidates.sort(
                    key=lambda n: n.get("metadata", {}).get("in_degree", 0)
                    + n.get("metadata", {}).get("out_degree", 0),
                    reverse=True,
                )
                focus_node = candidates[0]
                seed_ids = [focus_node["id"]]
        else:
            seed_ids = [focus_node["id"]]
            # If user focused a class/interface, also seed its top methods so callers/callees show up!
            if focus_node["kind"] in {"class", "interface"} and focus_node.get("parent_id"):
                siblings = self.repo.get_child_nodes(repo_id, focus_node["parent_id"], level="L3_SYMBOL")
                members = [
                    s
                    for s in siblings
                    if s.get("metadata", {}).get("parent_symbol") == focus_node["qualified_name"]
                ]
                members.sort(
                    key=lambda n: n.get("metadata", {}).get("in_degree", 0)
                    + n.get("metadata", {}).get("out_degree", 0),
                    reverse=True,
                )
                for m in members[:5]:
                    seed_ids.append(m["id"])

        # Bidirectional bounded BFS on L3 edges (keep crisp readable call chain: max 14 nodes)
        visited: dict[str, int] = {sid: 0 for sid in seed_ids[:3]}
        direction_tag: dict[str, str] = {sid: "focus" for sid in seed_ids[:3]}
        max_upstream = 5
        max_downstream = 7
        conf_order = {"exact": 0, "inferred": 1, "heuristic": 2}

        # Upstream BFS (predecessors): prioritize exact & non-test callers; count hidden tests cleanly
        up_added = 0
        hidden_tests = 0
        focus_is_test = bool(focus_node.get("is_test"))
        up_q: deque[tuple[str, int]] = deque((sid, 0) for sid in seed_ids[:3])
        while up_q and up_added < max_upstream:
            curr, dist = up_q.popleft()
            if dist >= depth or curr not in g:
                continue
            preds = [
                (pred, g.edges[pred, curr])
                for pred in g.predecessors(curr)
                if g.edges[pred, curr].get("level") == "L3_SYMBOL"
                and (include_heuristic or g.edges[pred, curr].get("confidence") != "heuristic")
            ]
            preds.sort(
                key=lambda item: (
                    1 if g.nodes[item[0]].get("is_test") else 0,
                    0 if g.nodes[item[0]].get("kind") == "endpoint" else 1,
                    conf_order.get(item[1].get("confidence", "heuristic"), 2),
                )
            )
            for pred, _edata in preds:
                if not include_tests and not focus_is_test and g.nodes[pred].get("is_test"):
                    hidden_tests += 1
                    continue
                if pred not in visited:
                    visited[pred] = dist + 1
                    direction_tag[pred] = "upstream"
                    up_added += 1
                    up_q.append((pred, dist + 1))
                    if up_added >= max_upstream:
                        break

        # Downstream BFS (successors): prioritize exact & cross-file callees
        down_added = 0
        focus_file = focus_node.get("file_path")
        down_q: deque[tuple[str, int]] = deque((sid, 0) for sid in seed_ids[:3])
        while down_q and down_added < max_downstream:
            curr, dist = down_q.popleft()
            if dist >= depth or curr not in g:
                continue
            succs = [
                (succ, g.edges[curr, succ])
                for succ in g.successors(curr)
                if g.edges[curr, succ].get("level") == "L3_SYMBOL"
                and (include_heuristic or g.edges[curr, succ].get("confidence") != "heuristic")
            ]
            succs.sort(
                key=lambda item: (
                    0 if g.nodes[item[0]].get("file_path") != focus_file else 1,
                    conf_order.get(item[1].get("confidence", "heuristic"), 2),
                )
            )
            for succ, _edata in succs:
                if succ not in visited:
                    visited[succ] = dist + 1
                    direction_tag[succ] = "downstream"
                    down_added += 1
                    down_q.append((succ, dist + 1))
                    if down_added >= max_downstream:
                        break

        node_ids = list(visited.keys())
        nodes = self.repo.get_nodes_by_ids(repo_id, node_ids)
        from app.services.git_evolution_service import extract_error_branches_from_source

        repo_root = repo_meta["root_path"]
        for n in nodes:
            err_branches = (
                extract_error_branches_from_source(repo_root, n.get("file_path"), n.get("start_line"), n.get("end_line"))
                if n["kind"] not in {"table", "cache"}
                else []
            )
            n["metadata"] = {
                **n.get("metadata", {}),
                "hop": visited.get(n["id"], 0),
                "chain_role": direction_tag.get(n["id"], "neighbor"),
                "is_focus": n["id"] == focus_node["id"],
                "error_branches": err_branches,
            }

        node_set = set(node_ids)
        edges: list[dict[str, Any]] = []
        for u in node_set:
            if u not in g:
                continue
            for v in g.successors(u):
                if v not in node_set:
                    continue
                edata = g.edges[u, v]
                if edata.get("level") != "L3_SYMBOL":
                    continue
                if not include_heuristic and edata.get("confidence") == "heuristic":
                    continue
                edges.append(
                    {
                        "id": edata["id"],
                        "repo_id": repo_id,
                        "level": edata["level"],
                        "source_id": u,
                        "target_id": v,
                        "kind": edata["kind"],
                        "confidence": edata["confidence"],
                        "weight": edata["weight"],
                        "evidence_file": edata.get("evidence_file"),
                        "evidence_line": edata.get("evidence_line"),
                    }
                )

        # Build breadcrumbs: Repo (L1) -> Module (L2) -> Symbol (L3)
        breadcrumbs: list[dict[str, Any]] = [
            {"level": "L1", "id": None, "label": repo_meta["name"]},
        ]
        mod_id = focus_node.get("metadata", {}).get("module_id")
        if not mod_id and focus_node.get("parent_id"):
            parent_file = self.repo.get_node(repo_id, focus_node["parent_id"])
            if parent_file and parent_file["level"] == "L2_FILE":
                mod_id = parent_file.get("parent_id")
        if mod_id:
            mod_node = self.repo.get_node(repo_id, mod_id)
            if mod_node:
                breadcrumbs.append({"level": "L2", "id": mod_node["id"], "label": mod_node["name"]})
        breadcrumbs.append({"level": "L3", "id": focus_node["id"], "label": focus_node["name"]})

        return {
            "level": "L3",
            "focus_id": focus_node["id"],
            "breadcrumbs": breadcrumbs,
            "nodes": nodes,
            "edges": edges,
            "stats": {
                "node_count": len(nodes),
                "edge_count": len(edges),
                "depth": depth,
                "hidden_test_count": hidden_tests,
            },
        }
