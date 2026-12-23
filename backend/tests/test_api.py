from __future__ import annotations

import json
import time
from pathlib import Path
from fastapi.testclient import TestClient

from app.main import create_app

FIXTURE_ROOT = Path(__file__).resolve().parent / "fixtures" / "sample_polyglot"


def _parse_sse(raw_text: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    cur_event = "message"
    cur_data: list[str] = []
    for line in raw_text.splitlines():
        if line.startswith("event:"):
            cur_event = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            cur_data.append(line.split(":", 1)[1].strip())
        elif line.strip() == "":
            if cur_data:
                events.append((cur_event, json.loads("\n".join(cur_data))))
                cur_event = "message"
                cur_data = []
    if cur_data:
        events.append((cur_event, json.loads("\n".join(cur_data))))
    return events


def _index_fixture(client: TestClient) -> str:
    res = client.post(
        "/api/repos/index",
        json={"root_path": str(FIXTURE_ROOT), "name": "Sample Polyglot Fixture"},
    )
    assert res.status_code == 200
    body = res.json()
    repo_id = body["repo_id"]
    assert body["status"] == "indexing"

    # Poll /status until ready
    deadline = time.time() + 15
    status_body = {}
    while time.time() < deadline:
        st = client.get(f"/api/repos/{repo_id}/status")
        assert st.status_code == 200
        status_body = st.json()
        if status_body["status"] == "ready":
            break
        assert status_body["status"] != "failed", status_body.get("error_message")
        time.sleep(0.05)

    assert status_body["status"] == "ready"
    assert status_body["stage"] == "done"
    assert status_body["scanned_files"] >= 10
    assert status_body["node_count"] >= 20
    return repo_id


def test_full_api_workflow_all_nine_endpoints(tmp_path: Path):
    app = create_app(tmp_path / "api_test.db")
    client = TestClient(app)

    # Health check
    h = client.get("/api/health")
    assert h.status_code == 200
    assert h.json()["status"] == "ok"

    # 1 & 3: POST /api/repos/index + GET /api/repos/{id}/status
    repo_id = _index_fixture(client)

    # 2: GET /api/repos
    repos_res = client.get("/api/repos")
    assert repos_res.status_code == 200
    repos = repos_res.json()["repos"]
    assert len(repos) == 1
    assert repos[0]["id"] == repo_id
    assert repos[0]["l1_count"] == 4

    # 4: GET /api/repos/{id}/graph (L1 -> L2 -> L3)
    g1 = client.get(f"/api/repos/{repo_id}/graph", params={"level": "L1"})
    assert g1.status_code == 200
    l1_data = g1.json()
    assert len(l1_data["nodes"]) == 4

    java_mod = next(n for n in l1_data["nodes"] if n["name"] == "backend-java")
    g2 = client.get(f"/api/repos/{repo_id}/graph", params={"level": "L2", "focus_id": java_mod["id"]})
    assert g2.status_code == 200
    assert any(n["name"] == "OrderServiceImpl.java" for n in g2.json()["nodes"])

    # 7: GET /api/repos/{id}/search
    search_res = client.get(f"/api/repos/{repo_id}/search", params={"q": "reserveSlot"})
    assert search_res.status_code == 200
    items = search_res.json()["items"]
    assert len(items) >= 1
    reserve_node = next(i for i in items if i["level"] == "L3_SYMBOL" and i["name"] == "reserveSlot")

    g3 = client.get(f"/api/repos/{repo_id}/graph", params={"level": "L3", "focus_id": reserve_node["id"], "depth": 2})
    assert g3.status_code == 200
    assert any(n["name"].startswith("submitOrder") for n in g3.json()["nodes"])

    # 5: GET /api/repos/{id}/impact
    imp_res = client.get(f"/api/repos/{repo_id}/impact", params={"node_id": reserve_node["id"], "depth": 3})
    assert imp_res.status_code == 200
    imp = imp_res.json()
    assert imp["origin"]["name"] == "reserveSlot"
    assert imp["summary"]["affected_endpoints"] >= 1
    assert imp["summary"]["related_tests_count"] >= 1
    assert len(imp["edges"]) >= 2

    # 6: GET /api/repos/{id}/file (valid + Vue file + path traversal attacks)
    vue_rel = "web-vue/src/views/OrderDashboard.vue"
    file_res = client.get(
        f"/api/repos/{repo_id}/file",
        params={"path": vue_rel, "start_line": 17, "end_line": 23},
    )
    assert file_res.status_code == 200
    fdata = file_res.json()
    assert fdata["language"] == "vue"
    assert fdata["highlight"] == [17, 23]
    assert any("handleCreateOrder" in ln["text"] for ln in fdata["lines"])

    for malicious in ("../../Windows/win.ini", "../../../etc/passwd", "C:/Windows/win.ini", "..\\..\\secret.txt"):
        bad = client.get(f"/api/repos/{repo_id}/file", params={"path": malicious})
        assert bad.status_code in (400, 403), f"Expected 400/403 for {malicious}, got {bad.status_code}"

    # 9: POST /api/repos/{id}/annotate (read-only virtual annotations + SQLite cache + disk untouched)
    target_rel = "backend-java/src/main/java/com/atlas/order/OrderServiceImpl.java"
    target_abs = FIXTURE_ROOT / target_rel
    before_bytes = target_abs.read_bytes()

    ann1 = client.post(
        f"/api/repos/{repo_id}/annotate",
        json={"path": target_rel, "start_line": 1, "end_line": 28},
    )
    assert ann1.status_code == 200
    a1 = ann1.json()
    assert a1["source"] == "ast_fallback"
    assert a1["cached"] is False
    assert len(a1["annotations"]) >= 2
    assert all(1 <= item["line"] <= 30 and item["text"] for item in a1["annotations"])

    # Second call hits SQLite ai_cache
    ann2 = client.post(
        f"/api/repos/{repo_id}/annotate",
        json={"path": target_rel, "start_line": 1, "end_line": 28},
    )
    assert ann2.status_code == 200
    a2 = ann2.json()
    assert a2["cached"] is True
    assert a2["annotations"] == a1["annotations"]

    # Confirm original source file on disk is strictly unmodified
    assert target_abs.read_bytes() == before_bytes

    # Path traversal blocked on /annotate too
    bad_ann = client.post(
        f"/api/repos/{repo_id}/annotate",
        json={"path": "../../Windows/win.ini"},
    )
    assert bad_ann.status_code in (400, 403)

    # 8: POST /api/repos/{id}/explain (SSE stream + static fallback + verified evidence)
    exp_res = client.post(
        f"/api/repos/{repo_id}/explain",
        json={"node_id": reserve_node["id"], "mode": "architecture"},
    )
    assert exp_res.status_code == 200
    assert "text/event-stream" in exp_res.headers["content-type"]
    events = _parse_sse(exp_res.text)
    event_names = [name for name, _ in events]
    assert event_names == ["summary", "dataflow", "evidence", "risks", "done"]
    ev_payload = dict(events)["evidence"]
    assert len(ev_payload["items"]) >= 1
    assert all(item["verified"] is True for item in ev_payload["items"])
    assert ev_payload["rejected_count"] == 0


def test_explain_evidence_verifier_rejects_hallucinations(tmp_path: Path):
    app = create_app(tmp_path / "verify_test.db")
    explain_svc = app.state.explain_service

    raw_citations = [
        # Valid citation
        {
            "path": "backend-java/src/main/java/com/atlas/order/InventoryGuard.java",
            "start_line": 7,
            "end_line": 12,
            "label": "InventoryGuard.java:7",
        },
        # Hallucinated non-existent file
        {
            "path": "backend-java/src/main/java/com/atlas/order/PhantomService.java",
            "start_line": 1,
            "end_line": 5,
            "label": "PhantomService.java:1",
        },
        # Out-of-bounds line number
        {
            "path": "backend-java/src/main/java/com/atlas/order/InventoryGuard.java",
            "start_line": 999,
            "end_line": 1005,
            "label": "InventoryGuard.java:999",
        },
        # Path traversal attempt
        {
            "path": "../../Windows/win.ini",
            "start_line": 1,
            "end_line": 2,
            "label": "win.ini:1",
        },
    ]

    verified, rejected = explain_svc.verify_evidence_items(str(FIXTURE_ROOT), raw_citations)
    assert len(verified) == 1
    assert verified[0]["path"].endswith("InventoryGuard.java")
    assert verified[0]["verified"] is True
    assert rejected == 3
