from __future__ import annotations

from collections import deque
from typing import Any

from app.db.repository import AtlasRepository
from app.services.graph_service import GraphService


class ImpactService:
    """Reverse-BFS blast radius analyzer with endpoint & related test discovery."""

    def __init__(self, repo: AtlasRepository, graph_service: GraphService) -> None:
        self.repo = repo
        self.graph_service = graph_service

    def analyze_impact(
        self,
        repo_id: str,
        node_id: str,
        depth: int = 3,
        include_heuristic: bool = False,
    ) -> dict[str, Any]:
        origin = self.repo.get_node(repo_id, node_id)
        if not origin:
            raise KeyError(f"Node not found: {node_id}")

        depth = max(1, min(depth, 5))
        g = self.graph_service.get_nx_graph(repo_id)

        # If user selected a class/interface, search callers of its methods internally,
        # but collapse all Hop 0 seeds onto the single origin card so the canvas stays clean!
        target_level = origin["level"]
        internal_seeds: set[str] = {origin["id"]}
        if target_level == "L3_SYMBOL" and origin["kind"] in {"class", "interface"} and origin.get("parent_id"):
            siblings = self.repo.get_child_nodes(repo_id, origin["parent_id"], level="L3_SYMBOL")
            for s in siblings:
                if s.get("metadata", {}).get("parent_symbol") == origin["qualified_name"]:
                    internal_seeds.add(s["id"])

        hops: dict[str, int] = {origin["id"]: 0}
        q: deque[tuple[str, int]] = deque((sid, 0) for sid in internal_seeds)
        seen_internal: set[str] = set(internal_seeds)
        impact_edges: dict[str, dict[str, Any]] = {}
        max_impacted = 16

        while q and len(hops) < max_impacted:
            curr, dist = q.popleft()
            if dist >= depth or curr not in g:
                continue

            preds = [
                (pred, g.edges[pred, curr])
                for pred in g.predecessors(curr)
                if g.edges[pred, curr].get("level") == target_level
                and (include_heuristic or g.edges[pred, curr].get("confidence") != "heuristic")
                and pred not in internal_seeds
            ]
            # Prioritize endpoints & non-test callers so top-16 blast radius highlights key APIs first
            preds.sort(
                key=lambda item: (
                    0 if g.nodes[item[0]].get("kind") == "endpoint" else 1,
                    1 if g.nodes[item[0]].get("is_test") else 0,
                    0 if item[1].get("confidence") == "exact" else 1,
                )
            )

            for pred, edata in preds:
                mapped_target = origin["id"] if curr in internal_seeds else curr
                edge_key = f"{pred}->{mapped_target}:{edata['kind']}"
                impact_edges[edge_key] = {
                    "id": edata["id"] if mapped_target == curr else f"imp-{pred}-{mapped_target}",
                    "repo_id": repo_id,
                    "level": edata["level"],
                    "source_id": pred,
                    "target_id": mapped_target,
                    "kind": edata["kind"],
                    "confidence": edata["confidence"],
                    "weight": edata["weight"],
                    "evidence_file": edata.get("evidence_file"),
                    "evidence_line": edata.get("evidence_line"),
                }

                if pred not in seen_internal and pred not in hops:
                    hops[pred] = dist + 1
                    q.append((pred, dist + 1))
                    if len(hops) >= max_impacted:
                        break

        # If target_level is L3 and no L3 callers were found, enrich with L2 file reverse callers
        if target_level == "L3_SYMBOL" and len(hops) == 1 and origin.get("parent_id"):
            file_id = origin["parent_id"]
            if file_id in g:
                for pred_f in list(g.predecessors(file_id))[:8]:
                    edata = g.edges[pred_f, file_id]
                    if edata.get("level") == "L2_FILE" and (
                        include_heuristic or edata.get("confidence") != "heuristic"
                    ):
                        if pred_f not in hops:
                            hops[pred_f] = 1
                            impact_edges[edata["id"]] = {
                                "id": edata["id"],
                                "repo_id": repo_id,
                                "level": edata["level"],
                                "source_id": pred_f,
                                "target_id": origin["id"],
                                "kind": edata["kind"],
                                "confidence": edata["confidence"],
                                "weight": edata["weight"],
                                "evidence_file": edata.get("evidence_file"),
                                "evidence_line": edata.get("evidence_line"),
                            }

        all_impacted_nodes = self.repo.get_nodes_by_ids(repo_id, hops.keys())
        node_by_id = {n["id"]: n for n in all_impacted_nodes}

        # Discover related tests:
        # 1) Test nodes directly reached via reverse BFS
        # 2) Test files in the repo that import any impacted file or share stem name (e.g. OrderService -> OrderServiceTest)
        impacted_file_paths = {n["file_path"] for n in all_impacted_nodes if n.get("file_path")}
        impacted_stems = {
            fp.rsplit("/", 1)[-1].rsplit(".", 1)[0].removesuffix("Impl").lower()
            for fp in impacted_file_paths
        }
        impacted_l2_ids = {
            n["id"] if n["level"] == "L2_FILE" else n.get("parent_id")
            for n in all_impacted_nodes
            if n["level"] == "L2_FILE" or n.get("parent_id")
        }

        related_tests_map: dict[str, dict[str, Any]] = {}
        for n in all_impacted_nodes:
            if n.get("is_test"):
                related_tests_map[n["id"]] = n

        # Scan L2 test files for naming / import match (cap synthetic additions for clarity)
        all_l2 = self.repo.get_nodes_by_level(repo_id, "L2_FILE")
        synthetic_added = 0
        for fnode in all_l2:
            if not fnode.get("is_test"):
                continue
            if fnode["id"] in related_tests_map or any(
                t.get("file_path") == fnode.get("file_path") for t in related_tests_map.values()
            ):
                continue
            fname_lower = fnode["name"].lower()
            imports_impacted = fnode["id"] in g and any(
                succ in impacted_l2_ids for succ in g.successors(fnode["id"])
            )
            stem_match = any(len(st) >= 6 and st in fname_lower for st in impacted_stems)
            if (imports_impacted or stem_match) and synthetic_added < 8:
                synthetic_added += 1
                related_tests_map[fnode["id"]] = fnode
                # Attach synthetic test edge for visualization if not already connected
                if fnode["id"] not in hops:
                    hops[fnode["id"]] = -1  # special marker for related regression test
                    node_by_id[fnode["id"]] = fnode
                    edge_id = f"reltest-{fnode['id']}-{origin['id']}"
                    impact_edges[edge_id] = {
                        "id": edge_id,
                        "repo_id": repo_id,
                        "level": target_level,
                        "source_id": fnode["id"],
                        "target_id": origin["id"],
                        "kind": "TESTS",
                        "confidence": "exact" if imports_impacted else "inferred",
                        "weight": 1,
                        "evidence_file": fnode.get("file_path"),
                        "evidence_line": 1,
                    }

        def classify_role(n: dict[str, Any], hop: int) -> str:
            if n["id"] == origin["id"] or hop == 0:
                return "origin"
            if n.get("is_test") or hop == -1:
                return "test"
            if n["kind"] == "endpoint":
                return "endpoint"
            if hop == 1:
                return "direct_caller"
            return "indirect_caller"

        impacted_list: list[dict[str, Any]] = []
        impacted_endpoints: list[dict[str, Any]] = []
        affected_modules: set[str] = set()
        affected_files: set[str] = set()

        for nid, hop in sorted(
            hops.items(),
            key=lambda kv: (99 if kv[1] == -1 else kv[1], node_by_id.get(kv[0], {}).get("name", "")),
        ):
            n = node_by_id.get(nid)
            if not n:
                continue
            role = classify_role(n, hop)
            mod_name = n.get("metadata", {}).get("module_name") or (
                n["name"] if n["level"] == "L1_MODULE" else ""
            )
            if mod_name:
                affected_modules.add(mod_name)
            if n.get("file_path") and role != "test":
                affected_files.add(n["file_path"])

            item = {
                "id": n["id"],
                "name": n["name"],
                "qualified_name": n["qualified_name"],
                "level": n["level"],
                "kind": n["kind"],
                "language": n.get("language"),
                "file_path": n.get("file_path"),
                "start_line": n.get("start_line"),
                "end_line": n.get("end_line"),
                "hop": hop,
                "role": role,
                "is_test": bool(n.get("is_test")) or role == "test",
                "module_name": mod_name,
                "route": n.get("metadata", {}).get("route"),
                "http_method": n.get("metadata", {}).get("http_method"),
                "loc": n.get("loc", 0),
                "metadata": n.get("metadata", {}),
            }
            impacted_list.append(item)
            if n["kind"] == "endpoint" and n["id"] != origin["id"]:
                impacted_endpoints.append(item)

        related_tests = [item for item in impacted_list if item["role"] == "test"]
        non_test_non_origin = [item for item in impacted_list if item["role"] not in {"origin", "test"}]

        if len(impacted_endpoints) >= 2 or len(affected_files) >= 5:
            risk_level = "high"
        elif len(non_test_non_origin) >= 2:
            risk_level = "medium"
        else:
            risk_level = "low"

        suggested_commands = self._suggest_regression_commands(related_tests)

        return {
            "origin": next((i for i in impacted_list if i["id"] == origin["id"]), origin),
            "depth": depth,
            "include_heuristic": include_heuristic,
            "impacted_nodes": impacted_list,
            "edges": list(impact_edges.values()),
            "impacted_endpoints": impacted_endpoints,
            "related_tests": related_tests,
            "summary": {
                "affected_nodes": len(non_test_non_origin),
                "affected_files": len(affected_files),
                "affected_endpoints": len(impacted_endpoints),
                "affected_modules": len(affected_modules),
                "related_tests_count": len(related_tests),
                "risk_level": risk_level,
                "suggested_commands": suggested_commands,
            },
        }

    @staticmethod
    def _suggest_regression_commands(related_tests: list[dict[str, Any]]) -> list[str]:
        cmds: list[str] = []
        seen: set[str] = set()
        for t in related_tests[:6]:
            fp = t.get("file_path") or ""
            lang = t.get("language") or ""
            cmd = ""
            if lang == "python":
                if "loadtest" in fp.lower():
                    cmd = f"python {fp}"
                else:
                    cmd = f"pytest {fp}"
            elif lang == "java":
                cls = fp.rsplit("/", 1)[-1].removesuffix(".java")
                cmd = f"mvn test -Dtest={cls}"
            elif lang in {"typescript", "javascript", "vue"}:
                cmd = f"npx vitest run {fp}"
            if cmd and cmd not in seen:
                seen.add(cmd)
                cmds.append(cmd)
        return cmds
