from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from app.parser.scanner import SUPPORTED_EXTENSIONS


class PathSecurityError(PermissionError):
    """Raised when a requested file escapes the indexed repository root."""


class SourceService:
    """Safe, read-only file reader with strict path traversal protection."""

    def resolve_safe_path(self, repo_root: str | Path, rel_path: str) -> Path:
        if not rel_path or rel_path.strip() == "":
            raise PathSecurityError("File path cannot be empty")

        raw = rel_path.replace("\\", "/")
        if raw.startswith("/") or (len(raw) >= 2 and raw[1] == ":"):
            raise PathSecurityError(f"Absolute paths are forbidden: {rel_path}")
        if "\x00" in raw:
            raise PathSecurityError("Null byte in path is forbidden")

        root_resolved = Path(repo_root).resolve()
        candidate = (root_resolved / raw).resolve()

        try:
            is_inside = candidate.is_relative_to(root_resolved)
        except ValueError:
            is_inside = False

        if not is_inside or candidate == root_resolved:
            raise PathSecurityError(f"Path traversal attempt blocked: {rel_path}")

        if not candidate.is_file():
            raise FileNotFoundError(f"File not found inside repository: {rel_path}")

        return candidate

    def read_file(
        self,
        repo_root: str | Path,
        rel_path: str,
        start_line: int | None = None,
        end_line: int | None = None,
        context_lines: int = 35,
    ) -> dict[str, Any]:
        abs_path = self.resolve_safe_path(repo_root, rel_path)
        text = abs_path.read_text(encoding="utf-8", errors="replace")
        all_lines = text.splitlines()
        total_lines = len(all_lines)
        ext = abs_path.suffix.lower()
        language = SUPPORTED_EXTENSIONS.get(ext, ext.lstrip(".") or "text")
        normalized_rel = abs_path.relative_to(Path(repo_root).resolve()).as_posix()

        hl_start = max(1, min(start_line or 1, max(1, total_lines)))
        hl_end = max(hl_start, min(end_line or hl_start, max(1, total_lines)))

        if start_line is not None or end_line is not None:
            win_start = max(1, hl_start - context_lines)
            win_end = min(total_lines, hl_end + context_lines)
        else:
            win_start = 1
            win_end = min(total_lines, 300)

        sliced_lines = [
            {"line": i, "text": all_lines[i - 1]}
            for i in range(win_start, win_end + 1)
        ] if total_lines > 0 else []

        slice_text = "\n".join(item["text"] for item in sliced_lines)
        sha = hashlib.sha256(slice_text.encode("utf-8")).hexdigest()[:24]
        has_comments = self._detect_comments(sliced_lines, language)

        return {
            "path": normalized_rel,
            "language": language,
            "total_lines": total_lines,
            "window": [win_start, win_end],
            "highlight": [hl_start, hl_end],
            "content": slice_text,
            "lines": sliced_lines,
            "has_comments": has_comments,
            "content_sha256": sha,
        }

    def validate_citation(
        self,
        repo_root: str | Path,
        rel_path: str,
        start_line: int,
        end_line: int | None = None,
    ) -> tuple[bool, int]:
        """Verify that rel_path exists safely inside repo_root and line bounds are valid."""
        try:
            abs_path = self.resolve_safe_path(repo_root, rel_path)
            lines = abs_path.read_text(encoding="utf-8", errors="replace").splitlines()
            total = len(lines)
            if total == 0:
                return False, 0
            e = end_line if end_line is not None else start_line
            if start_line < 1 or e < start_line or e > total:
                return False, total
            return True, total
        except (PathSecurityError, FileNotFoundError, OSError):
            return False, 0

    @staticmethod
    def _detect_comments(lines: list[dict[str, Any]], language: str) -> bool:
        comment_lines = 0
        for item in lines:
            t = item["text"].strip()
            if language == "python":
                if t.startswith("#") or t.startswith('"""') or t.startswith("'''"):
                    comment_lines += 1
            else:
                if t.startswith("//") or t.startswith("/*") or t.startswith("*"):
                    comment_lines += 1
        return comment_lines >= max(2, len(lines) // 18)
