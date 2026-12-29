from __future__ import annotations

import io
import json
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

import app.main as main_mod
from app.db.repository import AtlasRepository
from mcp_server import run_stdio_server


def test_lazy_default_app_export() -> None:
    assert hasattr(main_mod, "__getattr__")
    default_app = main_mod.app
    assert default_app is main_mod.app


def test_token_auth_middleware_cors_and_health(tmp_path: Path) -> None:
    db_path = tmp_path / "auth_test.db"
    token = "a" * 64
    origin = "http://tauri.localhost"
    app = main_mod.create_app(db_path=db_path, auth_token=token)
    client = TestClient(app)

    # Health bypasses auth
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    # Missing token returns 401 WITH CORS header
    missing = client.get("/api/repos", headers={"Origin": origin})
    assert missing.status_code == 401
    assert missing.headers.get("access-control-allow-origin") == origin

    # Wrong token returns 401 WITH CORS header
    wrong = client.get(
        "/api/repos",
        headers={"Origin": origin, "X-CodeAtlas-Token": "wrong"},
    )
    assert wrong.status_code == 401
    assert wrong.headers.get("access-control-allow-origin") == origin

    # OPTIONS preflight bypasses auth and allows custom header
    preflight = client.options(
        "/api/repos",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "x-codeatlas-token",
        },
    )
    assert preflight.status_code == 200
    allowed = preflight.headers.get("access-control-allow-headers", "").lower()
    assert "*" in allowed or "x-codeatlas-token" in allowed

    # Correct token succeeds
    ok = client.get(
        "/api/repos",
        headers={"Origin": origin, "X-CodeAtlas-Token": token},
    )
    assert ok.status_code == 200


def test_no_token_backward_compatibility(tmp_path: Path) -> None:
    db_path = tmp_path / "compat.db"
    app = main_mod.create_app(db_path=db_path, auth_token="")
    client = TestClient(app)
    res = client.get("/api/repos")
    assert res.status_code == 200


def test_repository_init_schema_if_missing_only(tmp_path: Path) -> None:
    db_path = tmp_path / "wal.db"
    repo_writer = AtlasRepository(db_path)
    repo_writer.upsert_repo("r1", "中文仓库", str(tmp_path / "repo"), status="ready")

    conn = sqlite3.connect(str(db_path))
    mode = str(conn.execute("PRAGMA journal_mode;").fetchone()[0]).lower()
    conn.close()
    assert mode == "wal"

    # Re-opening with init_schema_if_missing_only=True should succeed without rewriting schema
    repo_reader = AtlasRepository(db_path, init_schema_if_missing_only=True)
    repos = repo_reader.list_repos()
    assert len(repos) == 1
    assert repos[0]["name"] == "中文仓库"


def test_mcp_stdio_custom_stream_utf8(tmp_path: Path) -> None:
    db_path = tmp_path / "mcp.db"
    repo = AtlasRepository(db_path)
    repo.upsert_repo("r_zh", "中文MCP项目", str(tmp_path / "zh_repo"), status="ready")

    payload = "\n".join(
        [
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize"}),
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {"name": "atlas_list_repos", "arguments": {}},
                }
            ),
        ]
    ) + "\n"
    out = io.StringIO()
    run_stdio_server(db_path=db_path, in_stream=io.StringIO(payload), out_stream=out)
    lines = [line for line in out.getvalue().splitlines() if line.strip()]
    assert len(lines) == 2
    first = json.loads(lines[0])
    second = json.loads(lines[1])
    assert first["id"] == 1 and "result" in first
    assert "中文MCP项目" in second["result"]["content"][0]["text"]
