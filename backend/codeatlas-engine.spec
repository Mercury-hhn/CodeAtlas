# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
)

BACKEND_ROOT = Path(SPECPATH).resolve()
TS_CACHE = BACKEND_ROOT / "build" / "ts_cache"

if not (TS_CACHE / "grammars.json").is_file():
    raise SystemExit(
        f"Offline tree-sitter grammar bundle not found at {TS_CACHE / 'grammars.json'}. "
        "Run scripts/prefetch_ts_grammars.py first."
    )

datas = [
    (str(BACKEND_ROOT / "app" / "db" / "schema.sql"), "app/db"),
    (str(TS_CACHE / "grammars.json"), "ts_cache"),
    *collect_data_files("certifi"),
]

binaries = [
    *collect_dynamic_libs("tree_sitter"),
]

# Route bundled grammar native libs explicitly into `binaries` to prevent
# PyInstaller 6.x binary/data reclassification from relocating them.
for cache_file in TS_CACHE.iterdir():
    if cache_file.is_file() and cache_file.suffix.lower() in {".dll", ".so", ".dylib", ".pyd"}:
        binaries.append((str(cache_file), "ts_cache"))

hiddenimports = [
    "anyio._backends._asyncio",
    "sse_starlette",
    "sse_starlette.sse",
    "httpx",
    "httpcore",
    "h11",
    "jiter",
    "openai",
    "mcp_server",
    *collect_submodules("uvicorn"),
    *collect_submodules("pydantic"),
    *collect_submodules("pydantic_settings"),
    *collect_submodules("pathspec"),
]

excludes = [
    "tree_sitter_language_pack",
    "pytest",
    "_pytest",
    "pluggy",
    "iniconfig",
    "tkinter",
    "_tkinter",
    "matplotlib",
    "scipy",
    "numpy",
    "pandas",
    "PIL",
    "IPython",
    "jupyter",
]

a = Analysis(
    [str(BACKEND_ROOT / "desktop_entry.py")],
    pathex=[str(BACKEND_ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="codeatlas-engine",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="codeatlas-engine",
)
