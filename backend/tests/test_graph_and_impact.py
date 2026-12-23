from __future__ import annotations

from pathlib import Path

from app.db.repository import AtlasRepository
from app.parser.graph_builder import build_repository_graph
from app.parser.scanner import scan_repository
from app.services.graph_service import GraphService
from app.services.impact_service import ImpactService

FIXTURE_ROOT = Path(__file__).resolve().parent / "fixtures" / "sample_polyglot"


def _build_and_persist(tmp_path: Path):
    repo = AtlasRepository(tmp_path / "test_atlas.db")
    repo_meta = repo.upsert_repo("repo-sample", "Sample Polyglot", str(FIXTURE_ROOT), status="indexing")
    scanned = scan_repository(FIXTURE_ROOT)
    built = build_repository_graph(repo_meta["id"], scanned, FIXTURE_ROOT)
    node_count, edge_count = repo.replace_repo_graph(repo_meta["id"], built.nodes, built.edges)
    repo.update_repo_status(
        repo_meta["id"],
        "ready",
        file_count=built.file_count,
        node_count=node_count,
        edge_count=edge_count,
        languages=built.languages,
        parse_duration_ms=42,
    )
    graph_svc = GraphService(repo)
    graph_svc.put_nx_graph(repo_meta["id"], built.nx_graph)
    impact_svc = ImpactService(repo, graph_svc)
    return repo, repo_meta["id"], built, graph_svc, impact_svc


def test_graph_builder_levels_confidence_and_sqlite_persistence(tmp_path: Path):
    repo, repo_id, built, graph_svc, _ = _build_and_persist(tmp_path)

    # Verify L1 modules (4 top-level dirs in sample_polyglot)
    l1 = graph_svc.get_graph(repo_id, level="L1")
    l1_names = {n["name"] for n in l1["nodes"]}
    assert l1_names == {"backend-java", "service-python", "web-ts", "web-vue"}
    assert len(l1["edges"]) >= 2  # web-vue -> web-ts -> backend-java/service-python

    # Verify confidence tiers exist and exact edges are captured
    assert built.confidence_counts["exact"] >= 4
    assert built.confidence_counts["inferred"] >= 2

    # Drill down L1 -> L2 for backend-java
    java_mod = next(n for n in l1["nodes"] if n["name"] == "backend-java")
    l2 = graph_svc.get_graph(repo_id, level="L2", focus_id=java_mod["id"])
    l2_names = {n["name"] for n in l2["nodes"]}
    assert "OrderController.java" in l2_names
    assert "OrderServiceImpl.java" in l2_names
    assert "InventoryGuard.java" in l2_names
    assert len(l2["breadcrumbs"]) == 2

    # Drill down L2 -> L3 for OrderServiceImpl.submitOrder(String, String)
    matches = repo.search_nodes(repo_id, "submitOrder")
    impl_submit = next(
        m
        for m in matches
        if m["level"] == "L3_SYMBOL" and "OrderServiceImpl.submitOrder(String, String)" in m["qualified_name"]
    )
    l3 = graph_svc.get_graph(repo_id, level="L3", focus_id=impl_submit["id"], depth=2)
    l3_names = {n["name"] for n in l3["nodes"]}
    # Should see upstream OrderController.createOrder and downstream InventoryGuard.reserveSlot
    assert "createOrder" in l3_names
    assert "reserveSlot" in l3_names
    assert len(l3["breadcrumbs"]) == 3


def test_reverse_bfs_impact_and_related_tests(tmp_path: Path):
    repo, repo_id, _, _, impact_svc = _build_and_persist(tmp_path)

    # Change target: InventoryGuard.reserveSlot (deepest core method)
    matches = repo.search_nodes(repo_id, "reserveSlot")
    origin = next(m for m in matches if m["level"] == "L3_SYMBOL")

    impact = impact_svc.analyze_impact(repo_id, origin["id"], depth=3, include_heuristic=False)
    by_name = {n["name"]: n for n in impact["impacted_nodes"]}

    # Hop 0: reserveSlot
    assert by_name["reserveSlot"]["hop"] == 0
    assert by_name["reserveSlot"]["role"] == "origin"

    # Hop 1: OrderServiceImpl.submitOrder(String, String) directly calls reserveSlot
    assert "submitOrder(String, String)" in by_name
    assert by_name["submitOrder(String, String)"]["hop"] == 1

    # Hop 2: OrderController.createOrder calls OrderService.submitOrder -> OrderServiceImpl.submitOrder
    assert "createOrder" in by_name
    assert by_name["createOrder"]["hop"] == 2
    assert any(ep["name"] == "createOrder" for ep in impact["impacted_endpoints"])

    # Related tests should catch OrderServiceTest!
    test_files = {t["file_path"] for t in impact["related_tests"]}
    assert any("OrderServiceTest.java" in fp for fp in test_files)
    assert impact["summary"]["affected_endpoints"] >= 1
    assert impact["summary"]["related_tests_count"] >= 1
