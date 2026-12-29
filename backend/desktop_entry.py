from __future__ import annotations

import multiprocessing

# Must execute before any other runtime imports for frozen PyInstaller binaries.
multiprocessing.freeze_support()

import argparse
import logging
import os
import sys
import threading
import time
import warnings
from pathlib import Path
from typing import Any


def _ensure_backend_on_path() -> None:
    if not getattr(sys, "frozen", False):
        backend_dir = str(Path(__file__).resolve().parent)
        if backend_dir not in sys.path:
            sys.path.insert(0, backend_dir)


def _start_parent_watchdog(parent_pid: int, server: Any) -> None:
    """Exit gracefully if parent desktop shell dies unexpectedly."""
    if parent_pid <= 0:
        return

    def _trigger_exit() -> None:
        server.should_exit = True
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            time.sleep(0.1)
        os._exit(0)

    def _watch_windows() -> None:
        import ctypes
        from ctypes import wintypes

        SYNCHRONIZE = 0x00100000
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        INFINITE = 0xFFFFFFFF

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        handle = kernel32.OpenProcess(
            SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION,
            False,
            parent_pid,
        )
        if not handle:
            _trigger_exit()
            return
        try:
            kernel32.WaitForSingleObject(handle, INFINITE)
        finally:
            kernel32.CloseHandle(handle)
        _trigger_exit()

    def _watch_posix() -> None:
        while True:
            time.sleep(1.0)
            if os.getppid() == 1:
                _trigger_exit()
                return
            try:
                os.kill(parent_pid, 0)
            except OSError:
                _trigger_exit()
                return

    target = _watch_windows if sys.platform == "win32" else _watch_posix
    thread = threading.Thread(target=target, name="codeatlas-parent-watchdog", daemon=True)
    thread.start()


def _configure_stderr_logging() -> None:
    root = logging.getLogger()
    for handler in list(root.handlers):
        root.removeHandler(handler)
    stderr_handler = logging.StreamHandler(sys.stderr)
    stderr_handler.setFormatter(logging.Formatter("[%(levelname)s] %(name)s: %(message)s"))
    root.addHandler(stderr_handler)
    root.setLevel(logging.INFO)

    def _showwarning(message, category, filename, lineno, file=None, line=None):
        target = sys.stderr
        target.write(warnings.formatwarning(message, category, filename, lineno, line))
        target.flush()

    warnings.showwarning = _showwarning


def _run_serve(args: argparse.Namespace) -> None:
    os.environ["CODEATLAS_DB_PATH"] = str(Path(args.db_path).resolve())
    if args.auth_token:
        os.environ["CODEATLAS_AUTH_TOKEN"] = args.auth_token

    _ensure_backend_on_path()

    import uvicorn
    from app.main import create_app

    app = create_app(db_path=args.db_path, auth_token=args.auth_token or None)
    config = uvicorn.Config(
        app,
        host=args.host,
        port=args.port,
        reload=False,
        workers=1,
        access_log=False,
        use_colors=False,
        log_level="info",
    )
    server = uvicorn.Server(config)

    if args.parent_pid is not None:
        _start_parent_watchdog(args.parent_pid, server)

    server.run()


def _run_mcp(args: argparse.Namespace) -> None:
    # OS fd-level stdout isolation BEFORE importing any business module or native extension.
    rpc_fd = os.dup(1)
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    rpc_out = os.fdopen(rpc_fd, "w", encoding="utf-8", newline="\n", buffering=1)

    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8", errors="strict")

    _configure_stderr_logging()

    os.environ["CODEATLAS_DB_PATH"] = str(Path(args.db_path).resolve())
    _ensure_backend_on_path()

    from mcp_server import run_stdio_server

    try:
        run_stdio_server(db_path=args.db_path, in_stream=sys.stdin, out_stream=rpc_out)
    finally:
        try:
            rpc_out.flush()
            rpc_out.close()
        except Exception:
            pass


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="codeatlas-engine", description="CodeAtlas Desktop dual-mode engine")
    subparsers = parser.add_subparsers(dest="mode", required=True)

    serve = subparsers.add_parser("serve", help="Run HTTP/SSE backend service")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, required=True)
    serve.add_argument("--db-path", required=True)
    serve.add_argument("--auth-token", default=None)
    serve.add_argument("--parent-pid", type=int, default=None)

    mcp = subparsers.add_parser("mcp", help="Run local MCP stdio server")
    mcp.add_argument("--db-path", required=True)
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    if args.mode == "serve":
        _run_serve(args)
    elif args.mode == "mcp":
        _run_mcp(args)
    else:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
