from __future__ import annotations

import argparse
import http.client
import json
import os
import secrets
import shutil
import socket
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _clean_env(block_network: bool = False) -> dict[str, str]:
    env = {}
    if sys.platform == "win32":
        env["SYSTEMROOT"] = os.environ.get("SYSTEMROOT", r"C:\Windows")
        env["WINDIR"] = os.environ.get("WINDIR", r"C:\Windows")
        env["TEMP"] = os.environ.get("TEMP", tempfile.gettempdir())
        env["TMP"] = os.environ.get("TMP", tempfile.gettempdir())
        env["PATH"] = r"C:\Windows\System32;C:\Windows"
        env["COMSPEC"] = os.environ.get("COMSPEC", r"C:\Windows\System32\cmd.exe")
    else:
        env["PATH"] = "/usr/bin:/bin"
    # Explicitly strip any Python environment variables.
    for key in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV"):
        env.pop(key, None)
    if block_network:
        env["HTTP_PROXY"] = "http://127.0.0.1:1"
        env["HTTPS_PROXY"] = "http://127.0.0.1:1"
        env["NO_PROXY"] = ""
    return env


def _set_readonly_recursive(root: Path, readonly: bool) -> None:
    for path in root.rglob("*"):
        try:
            mode = path.stat().st_mode
            if readonly:
                os.chmod(path, mode & ~stat.S_IWRITE)
            else:
                os.chmod(path, mode | stat.S_IWRITE)
        except OSError:
            pass
    try:
        mode = root.stat().st_mode
        os.chmod(root, (mode & ~stat.S_IWRITE) if readonly else (mode | stat.S_IWRITE))
    except OSError:
        pass


def _http_request(
    port: int,
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    body: dict[str, Any] | None = None,
    timeout: float = 15.0,
) -> tuple[int, dict[str, str], str]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        req_headers = dict(headers or {})
        payload = None
        if body is not None:
            payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
            req_headers.setdefault("Content-Type", "application/json")
        conn.request(method, path, body=payload, headers=req_headers)
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8", errors="replace")
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, resp_headers, raw
    finally:
        conn.close()


def _wait_health(proc: subprocess.Popen[bytes], port: int, timeout: float = 20.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last_err = ""
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            out = (proc.stdout.read() if proc.stdout else b"").decode("utf-8", errors="replace")
            raise RuntimeError(f"Engine exited early with code {proc.returncode}:\n{out}")
        try:
            status, _, body = _http_request(port, "GET", "/api/health", timeout=2.0)
            if status == 200:
                return json.loads(body)
        except Exception as exc:
            last_err = str(exc)
        time.sleep(0.15)
    raise RuntimeError(f"Timed out waiting for /api/health on port {port}: {last_err}")


def _terminate_proc(proc: subprocess.Popen[Any]) -> None:
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=5.0)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5.0)


def _create_sample_repo(repo_dir: Path) -> None:
    repo_dir.mkdir(parents=True, exist_ok=True)
    (repo_dir / "OrderService.java").write_text(
        """package com.demo;
public class OrderService {
    // 创建订单核心方法
    public String createOrder(String userId) {
        return "order-" + userId;
    }
}
""",
        encoding="utf-8",
    )
    (repo_dir / "billing.py").write_text(
        """def calc_total(amount: float) -> float:
    \"\"\"计算订单总价\"\"\"
    return round(amount * 1.1, 2)
""",
        encoding="utf-8",
    )
    (repo_dir / "helper.js").write_text(
        """export function formatPrice(val) {
  return `¥${val}`;
}
""",
        encoding="utf-8",
    )
    (repo_dir / "types.ts").write_text(
        """export interface OrderItem {
  id: string;
  price: number;
}
export function sumItems(items: OrderItem[]): number {
  return items.reduce((acc, i) => acc + i.price, 0);
}
""",
        encoding="utf-8",
    )
    (repo_dir / "OrderCard.vue").write_text(
        """<template><div>{{ title }}</div></template>
<script setup lang="ts">
const title: string = '订单卡片';
function refreshOrder() {
  return title.length;
}
</script>
""",
        encoding="utf-8",
    )


def _wait_pid_exit(pid: int, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            STILL_ACTIVE = 259
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            kernel32.OpenProcess.restype = wintypes.HANDLE
            kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
            kernel32.GetExitCodeProcess.restype = wintypes.BOOL
            kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
            kernel32.CloseHandle.restype = wintypes.BOOL

            handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
            if not handle:
                return True
            try:
                code = wintypes.DWORD()
                if kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                    if code.value != STILL_ACTIVE:
                        return True
                else:
                    return True
            finally:
                kernel32.CloseHandle(handle)
        else:
            try:
                os.kill(pid, 0)
            except OSError:
                return True
        time.sleep(0.15)
    return False


def _port_is_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def run_smoke_tests(engine_dir: Path) -> None:
    exe_name = "codeatlas-engine.exe" if sys.platform == "win32" else "codeatlas-engine"
    if not (engine_dir / exe_name).is_file():
        raise FileNotFoundError(f"Engine executable not found: {engine_dir / exe_name}")

    temp_root = Path(tempfile.mkdtemp(prefix="codeatlas-smoke-"))
    copied_engine = temp_root / "engine"
    shutil.copytree(engine_dir, copied_engine)
    exe_path = copied_engine / exe_name

    work_dir = temp_root / "data"
    work_dir.mkdir(parents=True, exist_ok=True)
    db_path = work_dir / "codeatlas.db"
    sample_repo = temp_root / "中文样例仓"
    _create_sample_repo(sample_repo)

    proc: subprocess.Popen[bytes] | None = None
    no_tok_proc: subprocess.Popen[bytes] | None = None
    parent_proc: subprocess.Popen[str] | None = None
    try:
        # Mark engine directory strictly read-only to prove zero write dependency on install dir.
        _set_readonly_recursive(copied_engine, True)

        # --------------------------------------------------------------
        # Test 1: Read-only install dir + WAL DB initialization
        # --------------------------------------------------------------
        port = _find_free_port()
        token = secrets.token_hex(32)
        env = _clean_env(block_network=True)
        proc = subprocess.Popen(
            [
                str(exe_path),
                "serve",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--db-path",
                str(db_path),
                "--auth-token",
                token,
            ],
            cwd=str(copied_engine),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        health = _wait_health(proc, port)
        assert health.get("status") == "ok", f"Unexpected /api/health payload: {health}"

        conn = sqlite3.connect(str(db_path))
        journal_mode = str(conn.execute("PRAGMA journal_mode;").fetchone()[0]).lower()
        conn.close()
        assert journal_mode == "wal", f"Expected WAL journal_mode, got {journal_mode}"
        print("[PASS 1/6] Read-only engine directory + WAL SQLite init")

        # --------------------------------------------------------------
        # Test 2: Token auth + CORS headers + OPTIONS preflight
        # --------------------------------------------------------------
        origin = "http://tauri.localhost"
        s, h, b = _http_request(port, "GET", "/api/health")
        assert s == 200, f"/api/health expected 200, got {s}: {b}"

        s, h, b = _http_request(port, "GET", "/api/repos", headers={"Origin": origin})
        assert s == 401, f"Missing token expected 401, got {s}: {b}"
        assert h.get("access-control-allow-origin") == origin, f"Missing CORS header on 401: {h}"

        s, h, b = _http_request(
            port,
            "GET",
            "/api/repos",
            headers={"Origin": origin, "X-CodeAtlas-Token": "wrong-token"},
        )
        assert s == 401, f"Wrong token expected 401, got {s}: {b}"
        assert h.get("access-control-allow-origin") == origin, f"Missing CORS header on wrong-token 401: {h}"

        s, h, b = _http_request(
            port,
            "OPTIONS",
            "/api/repos",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "x-codeatlas-token",
            },
        )
        assert s == 200, f"OPTIONS preflight expected 200, got {s}: {b}"
        allow_headers = h.get("access-control-allow-headers", "").lower()
        assert "*" in allow_headers or "x-codeatlas-token" in allow_headers, (
            f"Preflight did not allow x-codeatlas-token: {h}"
        )

        s, h, b = _http_request(
            port,
            "GET",
            "/api/repos",
            headers={"Origin": origin, "X-CodeAtlas-Token": token},
        )
        assert s == 200, f"Valid token expected 200, got {s}: {b}"
        print("[PASS 2/6] Token auth + CORS on 401 + OPTIONS preflight")

        # --------------------------------------------------------------
        # Test 3: Offline 5-language Tree-sitter indexing + SSE stream
        # --------------------------------------------------------------
        s, _, b = _http_request(
            port,
            "POST",
            "/api/repos/index",
            headers={"X-CodeAtlas-Token": token},
            body={"root_path": str(sample_repo), "name": "中文测试仓库"},
            timeout=60.0,
        )
        assert s == 200, f"Index failed ({s}): {b}"
        indexed = json.loads(b)
        repo_id = indexed.get("repo_id") or indexed.get("id") or indexed.get("repo", {}).get("id")
        assert repo_id, f"Missing repo id in index response: {indexed}"

        # Poll /api/repos/{repo_id}/status until indexing finishes
        idx_deadline = time.monotonic() + 45.0
        status_data: dict[str, Any] = {}
        while time.monotonic() < idx_deadline:
            st_code, _, st_body = _http_request(
                port,
                "GET",
                f"/api/repos/{repo_id}/status",
                headers={"X-CodeAtlas-Token": token},
                timeout=10.0,
            )
            assert st_code == 200, f"Status check failed ({st_code}): {st_body}"
            status_data = json.loads(st_body)
            if status_data.get("status") == "ready":
                break
            if status_data.get("status") == "failed":
                raise RuntimeError(f"Indexing failed: {status_data}")
            time.sleep(0.2)
        else:
            raise RuntimeError(f"Indexing timed out: {status_data}")

        conn = sqlite3.connect(str(db_path))
        langs = {
            row[0]
            for row in conn.execute(
                "SELECT DISTINCT language FROM nodes WHERE repo_id = ? AND level = 'L2_FILE' AND language IS NOT NULL",
                (repo_id,),
            )
        }
        sym_count = conn.execute(
            "SELECT COUNT(*) FROM nodes WHERE repo_id = ? AND level = 'L3_SYMBOL'",
            (repo_id,),
        ).fetchone()[0]
        conn.close()
        expected_langs = {"java", "python", "javascript", "typescript", "vue"}
        assert expected_langs.issubset(langs), f"Missing parsed languages: expected {expected_langs}, got {langs}"
        assert sym_count >= 5, f"Expected >=5 L3 symbols across 5 languages, got {sym_count}"

        # Probe SSE endpoint with valid auth token (works offline without LLM key).
        s, h, b = _http_request(
            port,
            "POST",
            f"/api/repos/{repo_id}/ask",
            headers={"X-CodeAtlas-Token": token},
            body={"question": "这个仓库有哪些语言"},
            timeout=20.0,
        )
        assert s == 200, f"SSE /ask failed ({s}): {b}"
        assert "text/event-stream" in h.get("content-type", "").lower(), f"Expected SSE content-type, got {h}"
        assert "data:" in b, f"Expected SSE data frame, got: {b[:300]}"
        print(f"[PASS 3/6] Offline 5-language Tree-sitter ({sorted(langs)}, {sym_count} L3 symbols) + SSE")

        # --------------------------------------------------------------
        # Test 4: MCP stdout purity + concurrent WAL read + UTF-8 Chinese
        # --------------------------------------------------------------
        mcp_requests = "\n".join(
            [
                json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}),
                json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 3,
                        "method": "tools/call",
                        "params": {"name": "atlas_list_repos", "arguments": {}},
                    }
                ),
            ]
        ) + "\n"
        mcp_proc = subprocess.run(
            [str(exe_path), "mcp", "--db-path", str(db_path)],
            input=mcp_requests.encode("utf-8"),
            cwd=str(copied_engine),
            env=_clean_env(block_network=True),
            capture_output=True,
            timeout=20.0,
            check=False,
        )
        assert mcp_proc.returncode == 0, (
            f"MCP exited {mcp_proc.returncode}; stderr={mcp_proc.stderr.decode('utf-8', errors='replace')}"
        )
        raw_stdout = mcp_proc.stdout.decode("utf-8")
        lines = [line for line in raw_stdout.splitlines() if line.strip()]
        assert len(lines) == 3, f"Expected 3 pure JSON-RPC lines, got {len(lines)}: {lines}"
        parsed_resps = [json.loads(line) for line in lines]
        assert parsed_resps[0]["id"] == 1 and "result" in parsed_resps[0]
        assert parsed_resps[1]["id"] == 2 and "tools" in parsed_resps[1]["result"]
        repos_text = parsed_resps[2]["result"]["content"][0]["text"]
        assert "中文测试仓库" in repos_text, f"Chinese repo name missing from MCP output: {repos_text}"
        assert "database is locked" not in mcp_proc.stderr.decode("utf-8", errors="replace").lower()
        print("[PASS 4/6] MCP stdout JSON-RPC purity + concurrent WAL + UTF-8 Chinese")

        _terminate_proc(proc)
        proc = None

        # --------------------------------------------------------------
        # Test 5: --parent-pid orphan self-exit
        # --------------------------------------------------------------
        orphan_port = _find_free_port()
        orphan_pid_file = temp_root / "orphan.pid"
        parent_script = (
            "import subprocess, time, pathlib;"
            f"p = subprocess.Popen([{str(exe_path)!r}, 'serve', '--host', '127.0.0.1', "
            f"'--port', {str(orphan_port)!r}, '--db-path', {str(db_path)!r}, '--parent-pid', str(__import__('os').getpid())], "
            "stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL);"
            f"pathlib.Path({str(orphan_pid_file)!r}).write_text(str(p.pid), encoding='ascii');"
            "time.sleep(60)"
        )
        parent_proc = subprocess.Popen([sys.executable, "-c", parent_script])
        deadline = time.monotonic() + 10.0
        while not orphan_pid_file.exists() and time.monotonic() < deadline:
            time.sleep(0.1)
        assert orphan_pid_file.exists(), "Simulated parent failed to spawn engine child"
        child_pid = int(orphan_pid_file.read_text(encoding="ascii").strip())

        # Wait until child serves /api/health
        h_deadline = time.monotonic() + 15.0
        while time.monotonic() < h_deadline:
            try:
                st, _, _ = _http_request(orphan_port, "GET", "/api/health", timeout=1.0)
                if st == 200:
                    break
            except Exception:
                pass
            time.sleep(0.15)
        else:
            raise RuntimeError("Orphan test child never became healthy")

        parent_proc.kill()
        parent_proc.wait(timeout=5.0)
        parent_proc = None

        exited = _wait_pid_exit(child_pid, timeout=5.0)
        assert exited, f"Engine child PID {child_pid} did not self-exit within 5s after parent death"
        # Wait briefly for OS socket release
        p_deadline = time.monotonic() + 2.0
        while not _port_is_free(orphan_port) and time.monotonic() < p_deadline:
            time.sleep(0.1)
        assert _port_is_free(orphan_port), f"Orphan test port {orphan_port} still occupied"
        print("[PASS 5/6] --parent-pid orphan self-exit within <=5s")

        # --------------------------------------------------------------
        # Test 6: No-token backward compatibility
        # --------------------------------------------------------------
        compat_port = _find_free_port()
        no_tok_proc = subprocess.Popen(
            [
                str(exe_path),
                "serve",
                "--host",
                "127.0.0.1",
                "--port",
                str(compat_port),
                "--db-path",
                str(db_path),
            ],
            cwd=str(copied_engine),
            env=_clean_env(block_network=True),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        _wait_health(no_tok_proc, compat_port)
        s, _, b = _http_request(compat_port, "GET", "/api/repos")
        assert s == 200, f"No-token compat expected 200, got {s}: {b}"
        print("[PASS 6/6] No-token backward compatibility")
        print("ALL 6 SMOKE TESTS PASSED!")
    finally:
        if proc is not None:
            _terminate_proc(proc)
        if no_tok_proc is not None:
            _terminate_proc(no_tok_proc)
        if parent_proc is not None:
            _terminate_proc(parent_proc)
        _set_readonly_recursive(copied_engine, False)
        shutil.rmtree(temp_root, ignore_errors=True)


def main() -> None:
    backend_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description="Zero-Python isolated smoke test for CodeAtlas engine")
    parser.add_argument(
        "--engine-dir",
        default=str(backend_root / "dist" / "codeatlas-engine"),
        help="Path to PyInstaller --onedir output directory",
    )
    args = parser.parse_args()
    run_smoke_tests(Path(args.engine_dir).resolve())


if __name__ == "__main__":
    main()
