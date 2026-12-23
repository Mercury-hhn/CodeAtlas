from __future__ import annotations

import json
import shutil
import subprocess
import time
from pathlib import Path
from fastapi.testclient import TestClient

from app.main import create_app
from arch_gate import run_gate
from mcp_server import CodeAtlasMcpBackend

FIXTURE_ROOT = Path(__file__).resolve().parent / "fixtures" / "sample_polyglot"


def _git(cwd: Path, *args: str) -> str:
    res = subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True, encoding="utf-8")
    return res.stdout.strip()


def _index_repo(client: TestClient, root: Path, name: str = "Evolution Sandbox") -> str:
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


def test_v04_git_commit_comparison_pr_gate_hotspots_and_mcp_v04(tmp_path: Path):
    repo_dir = tmp_path / "evo_repo"
    shutil.copytree(FIXTURE_ROOT, repo_dir)
    # Add OrderDao.java in baseline so Controller -> OrderDao is a true Java layer violation when added in v2
    dao_file = repo_dir / "backend-java/src/main/java/com/atlas/order/OrderDao.java"
    dao_file.write_text(
        "package com.atlas.order;\n\npublic interface OrderDao {\n    int deleteById(String id);\n}\n",
        encoding="utf-8",
    )
    _git(repo_dir, "init")
    _git(repo_dir, "config", "user.email", "dev@codeatlas.local")
    _git(repo_dir, "config", "user.name", "Atlas Dev")
    _git(repo_dir, "add", ".")
    _git(repo_dir, "commit", "-m", "v1: initial polyglot baseline")
    c1 = _git(repo_dir, "rev-parse", "--short", "HEAD")

    # Commit 2: Modify InventoryGuard + add a Controller -> DAO layer violation & new write endpoint!
    ctrl_file = repo_dir / "backend-java/src/main/java/com/atlas/order/OrderController.java"
    ctrl_orig = ctrl_file.read_text(encoding="utf-8")
    ctrl_v2 = ctrl_orig.replace(
        "private final OrderService orderService;",
        "private final OrderService orderService;\n    private OrderDao orderDao;",
    ).replace(
        "    }\n}",
        (
            "    }\n\n"
            '    @PostMapping("/quick-cancel")\n'
            "    public String quickCancel(String orderId) {\n"
            "        try { return String.valueOf(orderDao.deleteById(orderId)); }\n"
            "        catch (RuntimeException ex) { throw new IllegalStateException(ex); }\n"
            "    }\n"
            "}"
        ),
    )
    ctrl_file.write_text(ctrl_v2, encoding="utf-8")

    guard_file = repo_dir / "backend-java/src/main/java/com/atlas/order/InventoryGuard.java"
    guard_orig = guard_file.read_text(encoding="utf-8")
    guard_file.write_text(
        guard_orig.replace(
            "return checkQuota(slotDate);",
            "if (slotDate == null) { throw new IllegalArgumentException(\"empty\"); }\n        return checkQuota(slotDate);",
        ),
        encoding="utf-8",
    )
    _git(repo_dir, "add", ".")
    _git(repo_dir, "commit", "-m", "v2: add quickCancel endpoint and direct OrderDao import")
    c2 = _git(repo_dir, "rev-parse", "--short", "HEAD")

    db_path = tmp_path / "v04_evo.db"
    app = create_app(db_path)
    client = TestClient(app)
    repo_id = _index_repo(client, repo_dir)

    # 1. Commit timeline lists both commits
    commits_resp = client.get(f"/api/repos/{repo_id}/git/commits")
    assert commits_resp.status_code == 200
    cdata = commits_resp.json()
    assert cdata["total"] == 2
    assert cdata["commits"][0]["short_hash"] == c2
    assert cdata["commits"][1]["short_hash"] == c1

    # 2. Visual Commit Architecture Diff + PR Gate (must detect Controller -> OrderDao BLOCK!)
    cmp_resp = client.get(f"/api/repos/{repo_id}/git/compare", params={"base": c1, "head": c2})
    assert cmp_resp.status_code == 200
    cmp_data = cmp_resp.json()
    assert cmp_data["summary"]["code_files_changed"] == 2
    assert cmp_data["summary"]["symbols_added"] >= 1
    assert any(s["name"] == "quickCancel" and s["status"] == "added" for s in cmp_data["symbol_diffs"])
    assert any(a["name"] == "quickCancel" for a in cmp_data["api_diffs"])
    assert cmp_data["gate"]["verdict"] == "BLOCK"
    layer_chk = next(c for c in cmp_data["gate"]["checks"] if c["id"] == "no_layer_violation")
    assert layer_chk["status"] == "block"
    assert len(cmp_data["diff_graph"]["nodes"]) >= 2
    assert any(e["status"] == "added" for e in cmp_data["diff_graph"]["edges"])

    # 3. Unified File Diff endpoint returns red/green line numbers
    fdiff_resp = client.get(
        f"/api/repos/{repo_id}/git/compare/file",
        params={
            "base": c1,
            "head": c2,
            "path": "backend-java/src/main/java/com/atlas/order/OrderController.java",
        },
    )
    assert fdiff_resp.status_code == 200
    fdiff = fdiff_resp.json()
    assert fdiff["additions"] >= 4
    assert any(ln["type"] == "add" and "quickCancel" in ln["text"] for ln in fdiff["lines"])

    # 4. Git Evolution Hotspots (Churn x Fan-in)
    hot_resp = client.get(f"/api/repos/{repo_id}/git/hotspots")
    assert hot_resp.status_code == 200
    hot = hot_resp.json()
    assert hot["commits_scanned"] == 2
    assert len(hot["items"]) >= 2
    assert any(it["name"] == "InventoryGuard.java" and it["churn_commits"] == 2 for it in hot["items"])

    # 5. Sequence Guard / Exception branches extracted into L3 graph metadata
    search_items = client.get(f"/api/repos/{repo_id}/search", params={"q": "quickCancel"}).json()["items"]
    qc = next(n for n in search_items if n["level"] == "L3_SYMBOL" and n["name"] == "quickCancel")
    l3_g = client.get(f"/api/repos/{repo_id}/graph", params={"level": "L3", "focus_id": qc["id"]}).json()
    qc_node = next(n for n in l3_g["nodes"] if n["id"] == qc["id"])
    assert len(qc_node["metadata"].get("error_branches", [])) >= 1

    # 6. CLI Arch Gate returns exit code 2 on BLOCK
    gate_exit = run_gate("Evolution Sandbox", c1, c2, db_path=db_path, as_json=False)
    assert gate_exit == 2

    # 7. MCP Server v0.4 exposes all 9 tools and executes the 4 new V0.4 tools cleanly
    mcp = CodeAtlasMcpBackend(db_path)
    init = mcp.handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert init["result"]["serverInfo"]["version"] == "0.4.0"
    tools = {t["name"] for t in mcp.handle_jsonrpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]}
    assert len(tools) == 9
    for idx, (tname, targs) in enumerate(
        [
            ("atlas_compare_commits", {"repo": "Evolution", "base": c1, "head": c2}),
            ("atlas_git_hotspots", {"repo": "Evolution", "days": 90}),
            ("atlas_get_table_lineage", {"repo": "Evolution", "table_name": "t_order"}),
            ("atlas_get_xray_fix_prompt", {"repo": "Evolution"}),
        ],
        start=20,
    ):
        resp = mcp.handle_jsonrpc(
            {"jsonrpc": "2.0", "id": idx, "method": "tools/call", "params": {"name": tname, "arguments": targs}}
        )
        assert resp["result"]["isError"] is False, f"{tname} failed: {resp}"
        payload = json.loads(resp["result"]["content"][0]["text"])
        if tname == "atlas_compare_commits":
            assert payload["gate"]["verdict"] == "BLOCK"
        elif tname == "atlas_get_table_lineage":
            assert payload["center"]["name"] == "t_order"
