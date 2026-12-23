from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
import pathspec


SUPPORTED_EXTENSIONS: dict[str, str] = {
    ".java": "java",
    ".py": "python",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".vue": "vue",
    ".lua": "lua",
}

DEFAULT_EXCLUDED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "node_modules",
        "target",
        "dist",
        "dev-dist",
        "build",
        "out",
        "bin",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".venv",
        "venv",
        "env",
        ".idea",
        ".vscode",
        ".omx",
        ".claude",
        ".agents",
        ".codex-logs",
        ".superpowers",
        ".impeccable",
        ".local",
        ".runtime",
        ".m2",
        ".maven",
        ".vite",
        ".nuxt",
        ".next",
        ".playwright-cli",
        "coverage",
        "playwright-report",
        "test-results",
        "acceptance-artifacts",
        "ui-audit",
        "backups",
        "outputs",
        "views.bak",
        "vendor",
        "third_party",
    }
)

EXCLUDED_PATH_SEGMENTS: tuple[str, ...] = (
    "/static/plugins/",
    "/webapp/plugins/",
    "/resources/static/js/element",
    "/public/plugins/",
    "/assets/vendor/",
)

EXCLUDED_FILE_PATTERNS: tuple[str, ...] = (
    ".min.js",
    ".bundle.js",
    ".d.ts",
)


@dataclass(slots=True)
class ScannedFile:
    abs_path: Path
    rel_path: str  # posix forward-slash path
    language: str
    size_bytes: int


def _load_gitignore(root_dir: Path) -> pathspec.PathSpec | None:
    patterns: list[str] = []
    gitignore = root_dir / ".gitignore"
    if gitignore.is_file():
        try:
            text = gitignore.read_text(encoding="utf-8", errors="ignore")
            for line in text.splitlines():
                stripped = line.strip()
                if stripped and not stripped.startswith("#"):
                    patterns.append(stripped)
        except OSError:
            pass
    if not patterns:
        return None
    return pathspec.PathSpec.from_lines("gitignore", patterns)


def _is_binary(file_path: Path) -> bool:
    try:
        with file_path.open("rb") as f:
            chunk = f.read(4096)
            return b"\x00" in chunk
    except OSError:
        return True


def _is_mybatis_xml(abs_path: Path, lower_name: str) -> bool:
    if not lower_name.endswith(".xml"):
        return False
    # Fast filename filter before reading head bytes
    if not (
        lower_name.endswith("dao.xml")
        or lower_name.endswith("mapper.xml")
        or "mapper" in lower_name
        or "dao" in lower_name
    ):
        return False
    try:
        head = abs_path.read_text(encoding="utf-8", errors="ignore")[:500]
        return "<mapper" in head
    except OSError:
        return False


def is_test_file(rel_path: str) -> bool:
    lower = rel_path.lower().replace("\\", "/")
    parts = lower.split("/")
    filename = parts[-1]
    if any(p in {"test", "tests", "__tests__", "spec", "specs", "eval"} for p in parts[:-1]):
        if any(tok in filename for tok in ("test", "spec", "loadtest", "benchmark")):
            return True
        if "/test/" in f"/{lower}":
            return True
    if (
        filename.startswith("test_")
        or filename.startswith("loadtest_")
        or filename.endswith("_test.py")
        or filename.endswith("test.java")
        or filename.endswith("tests.java")
        or ".spec." in filename
        or ".test." in filename
    ):
        return True
    return False


def scan_repository(
    root_path: Path | str,
    max_file_bytes: int = 1_048_576,
) -> list[ScannedFile]:
    """Scan a local repository respecting .gitignore, excluded build dirs, size limit, and binary files."""
    root = Path(root_path).resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"Repository path does not exist or is not a directory: {root}")

    root_spec = _load_gitignore(root)
    nested_specs: dict[Path, pathspec.PathSpec] = {}
    scanned: list[ScannedFile] = []

    for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        current_dir = Path(dirpath)
        rel_dir = current_dir.relative_to(root).as_posix()
        rel_dir_prefix = "" if rel_dir == "." else f"{rel_dir}/"

        if current_dir != root and ".gitignore" in filenames:
            spec = _load_gitignore(current_dir)
            if spec is not None:
                nested_specs[current_dir] = spec

        kept_dirs: list[str] = []
        for d in dirnames:
            if d in DEFAULT_EXCLUDED_DIRS or d.startswith(".tmp_") or d.startswith("tmp_"):
                continue
            rel_d = f"{rel_dir_prefix}{d}/"
            if root_spec and root_spec.match_file(rel_d):
                continue
            if _matches_nested_specs(current_dir, root, f"{d}/", nested_specs):
                continue
            kept_dirs.append(d)
        kept_dirs.sort()
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            lower_name = fname.lower()
            if any(lower_name.endswith(pat) for pat in EXCLUDED_FILE_PATTERNS):
                continue
            ext = Path(fname).suffix.lower()
            abs_file = current_dir / fname

            language = SUPPORTED_EXTENSIONS.get(ext)
            if not language and ext == ".xml" and _is_mybatis_xml(abs_file, lower_name):
                language = "xml"
            if not language:
                continue

            rel_file = f"{rel_dir_prefix}{fname}"
            rel_check = f"/{rel_file.lower()}"
            if any(seg in rel_check for seg in EXCLUDED_PATH_SEGMENTS):
                continue
            if root_spec and root_spec.match_file(rel_file):
                continue
            if _matches_nested_specs(current_dir, root, fname, nested_specs):
                continue

            try:
                stat = abs_file.stat()
            except OSError:
                continue
            if stat.st_size == 0 or stat.st_size > max_file_bytes:
                continue
            if _is_binary(abs_file):
                continue

            scanned.append(
                ScannedFile(
                    abs_path=abs_file,
                    rel_path=rel_file,
                    language=language,
                    size_bytes=stat.st_size,
                )
            )

    return scanned


def _matches_nested_specs(
    current_dir: Path,
    root: Path,
    item_rel_to_current: str,
    nested_specs: dict[Path, pathspec.PathSpec],
) -> bool:
    if not nested_specs:
        return False
    probe = current_dir
    while probe != root and probe in probe.parents or probe == current_dir:
        spec = nested_specs.get(probe)
        if spec is not None:
            rel_from_probe = (current_dir / item_rel_to_current.rstrip("/")).relative_to(probe).as_posix()
            if item_rel_to_current.endswith("/"):
                rel_from_probe += "/"
            if spec.match_file(rel_from_probe):
                return True
        if probe == root:
            break
        probe = probe.parent
    return False
