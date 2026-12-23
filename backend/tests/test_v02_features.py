from __future__ import annotations

import json
import shutil
import subprocess
import time
from pathlib import Path
from fastapi.testclient import TestClient

from app.main import create_app
from mcp_server import CodeAtlasMcpBackend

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


def _index_repo(client: TestClient, root: Path, name: str = "Sample V0.2") -> str:
    res = client.post("/api/repos/index", json={"root_path": str(root), "name": name})
    assert res.status_code == 200
    repo_id = res.json()["repo_id"]
    deadline = time.time() + 15
    while time.time() < deadline:
        st = client.get(f"/api/repos/{repo_id}/status").json()
        if st["status"] == "ready":
            return repo_id
        assert st["status"] != "failed", st.get("error_message")
        time.sleep(0.05)
    raise AssertionError("Indexing timed out")


def test_v02_llm_settings_masking_and_hot_reload(tmp_path: Path):
    app = create_app(tmp_path / "settings_v02.db")
    client = TestClient(app)

    g0 = client.get("/api/settings/llm").json()
    assert g0["configured"] is False
    assert g0["has_api_key"] is False
    assert len(g0["presets"]) >= 5

    # Save settings and verify key is masked in GET/PUT responses (never returned plaintext)
    secret_key = "dummy-unit-test-key-987654"
    upd = client.put(
        "/api/settings/llm",
        json={
            "provider_preset": "deepseek",
            "base_url": "https://api.deepseek.com/v1",
            "api_key": secret_key,
            "chat_model": "deepseek-chat",
            "fast_model": "deepseek-chat",
            "enabled": True,
        },
    )
    assert upd.status_code == 200
    body = upd.json()
    assert body["configured"] is True
    assert body["has_api_key"] is True
    assert secret_key not in json.dumps(body)
    assert body["api_key_masked"].startswith("dumm") and body["api_key_masked"].endswith("7654")

    # Health reflects hot-reloaded config without restart
    health = client.get("/api/health").json()
    assert health["llm_configured"] is True
    assert health["llm_model"] == "deepseek-chat"

    # Update model without resending key preserves existing stored key
    upd2 = client.put(
        "/api/settings/llm",
        json={
            "provider_preset": "deepseek",
            "base_url": "https://api.deepseek.com/v1",
            "chat_model": "deepseek-reasoner",
            "fast_model": "deepseek-chat",
            "enabled": True,
        },
    ).json()
    assert upd2["configured"] is True
    assert upd2["chat_model"] == "deepseek-reasoner"
    assert upd2["api_key_masked"].endswith("7654")

    # Clear key cleanly
    upd3 = client.put(
        "/api/settings/llm",
        json={
            "provider_preset": "deepseek",
            "base_url": "https://api.deepseek.com/v1",
            "chat_model": "deepseek-chat",
            "clear_api_key": True,
            "enabled": True,
        },
    ).json()
    assert upd3["configured"] is False
    assert upd3["has_api_key"] is False


def test_v02_engine2_overloads_calls_api_sql_tables_tours_ask_audit_export(tmp_path: Path):
    app = create_app(tmp_path / "engine2_v02.db")
    client = TestClient(app)
    repo_id = _index_repo(client, FIXTURE_ROOT)

    # 1. Java overload disambiguation: submitOrder(String, String) vs submitOrder(String)
    search_sub = client.get(f"/api/repos/{repo_id}/search", params={"q": "submitOrder"}).json()["items"]
    impl_methods = [
        m["name"] for m in search_sub if m["level"] == "L3_SYMBOL" and "OrderServiceImpl" in m["qualified_name"]
    ]
    assert "submitOrder(String, String)" in impl_methods
    assert "submitOrder(String)" in impl_methods

    # 2. Full-stack CALLS_API & SQL Table WRITES nodes/edges
    all_nodes = app.state.repo.get_all_nodes(repo_id)
    all_edges = app.state.repo.get_all_edges(repo_id)
    assert any(n["kind"] == "table" and n["name"] == "t_order" for n in all_nodes)
    assert any(e["kind"] == "WRITES" for e in all_edges)
    assert any(e["kind"] == "CALLS_API" for e in all_edges)

    # 3. Auto Tours discovery
    tours_resp = client.get(f"/api/repos/{repo_id}/tours")
    assert tours_resp.status_code == 200
    tours = tours_resp.json()["tours"]
    assert len(tours) >= 1
    assert len(tours[0]["steps"]) >= 2
    assert tours[0]["steps"][0]["narrative_beginner"]
    assert tours[0]["steps"][0]["narrative_engineer"]

    # 4. GraphRAG Ask-the-Atlas SSE (subgraph + answer + sequence + verified evidence)
    ask_resp = client.post(
        f"/api/repos/{repo_id}/ask",
        json={"question": "预约下单如何防超卖并写入数据库？", "persona": "beginner"},
    )
    assert ask_resp.status_code == 200
    ask_events = _parse_sse(ask_resp.text)
    ev_map = dict(ask_events)
    assert [name for name, _ in ask_events] == ["subgraph", "answer", "sequence", "evidence", "done"]
    assert len(ev_map["subgraph"]["nodes"]) >= 2
    assert ev_map["answer"]["answer"]
    assert all(item["verified"] is True for item in ev_map["evidence"]["items"])

    # 5. Architecture X-Ray Audit
    audit_resp = client.get(f"/api/repos/{repo_id}/audit")
    assert audit_resp.status_code == 200
    audit = audit_resp.json()
    assert 0 <= audit["health_score"] <= 100
    assert "category_counts" in audit

    # 6. Export Agent Context Pack & ARCHITECTURE.md & Mermaid
    node_ids = [n["id"] for n in ev_map["subgraph"]["nodes"][:5]]
    exp_agent = client.post(
        f"/api/repos/{repo_id}/export/context",
        json={"mode": "subgraph", "node_ids": node_ids, "format": "agent_md"},
    )
    assert exp_agent.status_code == 200
    assert "# CodeAtlas Agent Context Pack" in exp_agent.json()["content"]
    assert "```mermaid" in exp_agent.json()["content"]

    exp_arch = client.post(
        f"/api/repos/{repo_id}/export/context",
        json={"mode": "subgraph", "format": "architecture_md"},
    )
    assert exp_arch.status_code == 200
    assert "# ARCHITECTURE" in exp_arch.json()["content"]


def test_v02_git_diff_impact_and_local_mcp_server(tmp_path: Path):
    # Create isolated temporary git repository copied from fixture (never touch real user repos!)
    git_repo_dir = tmp_path / "sample_git_repo"
    shutil.copytree(FIXTURE_ROOT, git_repo_dir)
    subprocess.run(["git", "init"], cwd=git_repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@codeatlas.local"], cwd=git_repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "CodeAtlas Test"], cwd=git_repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "add", "."], cwd=git_repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "initial"], cwd=git_repo_dir, check=True, capture_output=True)

    # Modify InventoryGuard.reserveSlot (a core lower-level method) in working tree
    guard_file = git_repo_dir / "backend-java/src/main/java/com/atlas/order/InventoryGuard.java"
    orig_txt = guard_file.read_text(encoding="utf-8")
    guard_file.write_text(
        orig_txt.replace("return checkQuota(slotDate);", "return checkQuota(slotDate) && idempotencyKey != null;"),
        encoding="utf-8",
    )

    db_path = tmp_path / "git_mcp.db"
    app = create_app(db_path)
    client = TestClient(app)
    repo_id = _index_repo(client, git_repo_dir, name="Git Sandbox Repo")

    git_res = client.get(f"/api/repos/{repo_id}/impact/git", params={"target": "working_tree"})
    assert git_res.status_code == 200
    gdata = git_res.json()
    changed_names = {s["name"] for s in gdata["changed_symbols"]}
    assert "reserveSlot" in changed_names
    assert gdata["summary"]["affected_endpoints"] >= 1
    assert gdata["summary"]["related_tests_count"] >= 1
    assert any(ep["name"] == "createOrder" for ep in gdata["impacted_endpoints"])

    # Verify Local MCP Server JSON-RPC 2.0 protocol & all 5 tools!
    mcp = CodeAtlasMcpBackend(db_path)
    init_resp = mcp.handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert init_resp is not None and init_resp["result"]["serverInfo"]["name"] == "codeatlas-mcp"

    tools_resp = mcp.handle_jsonrpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    tool_names = {t["name"] for t in tools_resp["result"]["tools"]}
    assert {
        "atlas_list_repos",
        "atlas_get_call_chain",
        "atlas_git_diff_impact",
        "atlas_find_api_contract",
        "atlas_architecture_audit",
    }.issubset(tool_names)

    for idx, (tname, targs) in enumerate(
        [
            ("atlas_list_repos", {}),
            ("atlas_get_call_chain", {"repo": "Git Sandbox", "symbol": "reserveSlot"}),
            ("atlas_git_diff_impact", {"repo": "Git Sandbox", "diff_target": "working_tree"}),
            ("atlas_find_api_contract", {"repo": "Git Sandbox", "route_or_keyword": "/api/orders/submit"}),
            ("atlas_architecture_audit", {"repo": "Git Sandbox"}),
        ],
        start=10,
    ):
        call_resp = mcp.handle_jsonrpc(
            {"jsonrpc": "2.0", "id": idx, "method": "tools/call", "params": {"name": tname, "arguments": targs}}
        )
        assert call_resp["result"]["isError"] is False, f"Tool {tname} failed: {call_resp}"
        payload = json.loads(call_resp["result"]["content"][0]["text"])
        if tname == "atlas_find_api_contract":
            assert payload["total"] >= 1
            assert len(payload["contracts"][0]["frontend_callers"]) >= 1
