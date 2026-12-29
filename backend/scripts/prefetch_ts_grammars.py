from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

LANGS = ["java", "python", "javascript", "typescript", "tsx"]
LIB_EXTS = {".dll", ".so", ".dylib"}


def _dir_size_bytes(root: Path) -> int:
    return sum(p.stat().st_size for p in root.rglob("*") if p.is_file())


def _match_grammar_lib(libs_dir: Path, lang: str) -> Path:
    exact_candidates = []
    for path in sorted(libs_dir.iterdir()):
        if not path.is_file() or path.suffix.lower() not in LIB_EXTS:
            continue
        stem = path.stem
        # Strip leading lib prefix on POSIX if present
        norm = stem[3:] if stem.startswith("lib") else stem
        if norm == f"tree_sitter_{lang}" or norm.startswith(f"tree_sitter_{lang}_"):
            exact_candidates.append(path)
    if len(exact_candidates) != 1:
        raise RuntimeError(
            f"Expected exactly 1 grammar library for '{lang}' in {libs_dir}, "
            f"found {[p.name for p in exact_candidates]}"
        )
    return exact_candidates[0]


def _resolve_export_symbol(lib_path: Path) -> str:
    default_sym = lib_path.stem[3:] if lib_path.stem.startswith("lib") else lib_path.stem
    if sys.platform == "win32":
        try:
            import pefile

            pe = pefile.PE(str(lib_path))
            exports = [e.name.decode("ascii", errors="ignore") for e in pe.DIRECTORY_ENTRY_EXPORT.symbols if e.name]
            pe.close()
            if default_sym in exports:
                return default_sym
            ts_exports = [name for name in exports if name.startswith("tree_sitter_")]
            if len(ts_exports) == 1:
                return ts_exports[0]
            raise RuntimeError(f"Could not unambiguously match export symbol for {lib_path.name}: {exports}")
        except ImportError:
            pass
    return default_sym


def _verify_offline_readonly_subprocess(out_dir: Path) -> None:
    temp_root = Path(tempfile.mkdtemp(prefix="codeatlas-grammar-verify-"))
    copied = temp_root / "ts_cache"
    shutil.copytree(out_dir, copied)
    for path in copied.rglob("*"):
        try:
            os.chmod(path, path.stat().st_mode & ~stat.S_IWRITE)
        except OSError:
            pass
    try:
        os.chmod(copied, copied.stat().st_mode & ~stat.S_IWRITE)
    except OSError:
        pass

    verify_code = f"""
import ctypes, json
from pathlib import Path
from tree_sitter import Language, Parser

samples = {{
    "java": b"public class A {{ void f() {{}} }}",
    "python": b"def f(x):\\n    return x + 1\\n",
    "javascript": b"export function f(x) {{ return x; }}",
    "typescript": b"export function f(x: number): number {{ return x; }}",
    "tsx": b"export const C = () => <div />;",
}}

py_capsule_new = ctypes.pythonapi.PyCapsule_New
py_capsule_new.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_void_p]
py_capsule_new.restype = ctypes.py_object

cache_dir = Path({str(copied)!r})
manifest = json.loads((cache_dir / "grammars.json").read_text(encoding="utf-8"))
libs = []
for lang_name, entry in manifest.items():
    dll = ctypes.CDLL(str(cache_dir / entry["file"]))
    libs.append(dll)
    fn = getattr(dll, entry["symbol"])
    fn.restype = ctypes.c_void_p
    ptr = fn()
    assert ptr, f"Null pointer returned for {{lang_name}}"
    cap = py_capsule_new(ptr, b"tree_sitter.Language", None)
    lang = Language(cap)
    tree = Parser(lang).parse(samples[lang_name])
    assert tree is not None and not tree.root_node.has_error, (
        f"Parse error for {{lang_name}}: root={{tree.root_node.type}}"
    )
    print(f"OK {{lang_name}} ({{entry['file']}} -> {{entry['symbol']}})")
"""
    env = os.environ.copy()
    env["HTTP_PROXY"] = "http://127.0.0.1:1"
    env["HTTPS_PROXY"] = "http://127.0.0.1:1"
    env["NO_PROXY"] = ""
    try:
        proc = subprocess.run(
            [sys.executable, "-c", verify_code],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"Offline read-only verification failed (exit {proc.returncode}):\n"
                f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
            )
        print(proc.stdout.strip())
    finally:
        for path in copied.rglob("*"):
            try:
                os.chmod(path, path.stat().st_mode | stat.S_IWRITE)
            except OSError:
                pass
        try:
            os.chmod(copied, copied.stat().st_mode | stat.S_IWRITE)
        except OSError:
            pass
        shutil.rmtree(temp_root, ignore_errors=True)


def main() -> None:
    backend_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description="Prefetch offline tree-sitter grammars for CodeAtlas Desktop")
    parser.add_argument(
        "--output",
        default=str(backend_root / "build" / "ts_cache"),
        help="Output flat grammar directory (default: backend/build/ts_cache)",
    )
    args = parser.parse_args()

    out_dir = Path(args.output).resolve()
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    from tree_sitter_language_pack import PackConfig, pack_with_config

    manifest: dict[str, dict[str, str]] = {}
    with tempfile.TemporaryDirectory(prefix="codeatlas-ts-prefetch-", ignore_cleanup_errors=True) as tmp_dir:
        print(f"Prefetching {len(LANGS)} grammars via tree-sitter-language-pack: {', '.join(LANGS)}")
        cfg = PackConfig(cache_dir=tmp_dir, languages=LANGS)
        pack = pack_with_config(cfg)
        pack.prefetch(LANGS)
        libs_dir = Path(pack.cache_dir())

        for lang in LANGS:
            src_lib = _match_grammar_lib(libs_dir, lang)
            symbol = _resolve_export_symbol(src_lib)
            dst_lib = out_dir / src_lib.name
            shutil.copy2(src_lib, dst_lib)
            manifest[lang] = {"file": src_lib.name, "symbol": symbol}

    (out_dir / "grammars.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    total_mb = _dir_size_bytes(out_dir) / (1024 * 1024)
    print(f"Flat offline grammar bundle written to {out_dir} ({total_mb:.2f} MB)")

    _verify_offline_readonly_subprocess(out_dir)
    print(f"Offline read-only verification passed for all {len(LANGS)} languages.")


if __name__ == "__main__":
    main()
