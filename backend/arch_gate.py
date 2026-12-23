"""
CodeAtlas PR Architecture Gate CLI (V0.4).
Designed for local pre-commit hooks & GitHub Actions CI pipelines.

Usage:
  python backend/arch_gate.py --repo /path/to/your-repo --base HEAD~1 --head HEAD
  python backend/arch_gate.py --repo /path/to/your-repo --base HEAD --head WORKING_TREE --strict

Exit codes:
  0 = PASS (or WARN when --strict is not set)
  1 = WARN when --strict is set
  2 = BLOCK (new circular dependency or Controller->DAO layer violation detected)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import settings  # noqa: E402
from app.db.repository import AtlasRepository  # noqa: E402
from app.services.git_evolution_service import GitEvolutionService  # noqa: E402
from app.services.graph_service import GraphService  # noqa: E402
from app.services.index_service import IndexService  # noqa: E402


def run_gate(
    repo_arg: str,
    base_ref: str,
    head_ref: str,
    *,
    db_path: Path | None = None,
    strict: bool = False,
    as_json: bool = False,
) -> int:
    repo = AtlasRepository(db_path or settings.resolved_db_path)
    graph_svc = GraphService(repo)
    evo_svc = GitEvolutionService(repo, graph_svc)

    # Resolve by existing indexed repo ID/name/path, or auto-index if given a directory path
    repos = repo.list_repos()
    repo_id: str | None = None
    arg_low = repo_arg.strip().lower()
    arg_path = Path(repo_arg).resolve() if Path(repo_arg).exists() else None
    for r in repos:
        if r["id"].lower() == arg_low or arg_low in r["name"].lower():
            repo_id = r["id"]
            break
        if arg_path and Path(r["root_path"]).resolve() == arg_path:
            repo_id = r["id"]
            break

    if not repo_id:
        if arg_path and arg_path.is_dir():
            idx = IndexService(repo, graph_svc)
            indexed = idx.index_sync(str(arg_path))
            repo_id = indexed["id"]
        else:
            print(f"[CodeAtlas Gate] Repository not found: {repo_arg}", file=sys.stderr)
            return 2

    res = evo_svc.compare_commits(repo_id, base_ref=base_ref, head_ref=head_ref)
    verdict = res["gate"]["verdict"]

    if as_json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        s = res["summary"]
        print(
            f"[CodeAtlas Architecture Gate] {res['repo_name']} | "
            f"{res['base']['short_hash']} .. {res['head']['short_hash']} => {verdict}"
        )
        print(
            f"  Files: {s['total_files_changed']} (code {s['code_files_changed']}, test {s['test_files_changed']}) | "
            f"Symbols: +{s['symbols_added']} ~{s['symbols_modified']} -{s['symbols_removed']} | "
            f"Edges: +{s['edges_added']} -{s['edges_removed']} | APIs: {s['api_changes']}"
        )
        for chk in res["gate"]["checks"]:
            print(f"  - [{chk['status'].upper():5s}] {chk['title']}: {chk['detail']}")

    if verdict == "BLOCK":
        return 2
    if verdict == "WARN" and strict:
        return 1
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="CodeAtlas PR Architecture Gate CLI")
    parser.add_argument("--repo", required=True, help="Indexed repo name/id or local Git repository path")
    parser.add_argument("--base", default="HEAD~1", help="Base Git commit/ref (default: HEAD~1)")
    parser.add_argument("--head", default="HEAD", help="Head Git commit/ref or WORKING_TREE (default: HEAD)")
    parser.add_argument("--db", default=None, help="Optional SQLite DB path")
    parser.add_argument("--strict", action="store_true", help="Fail with exit code 1 on WARN as well as BLOCK")
    parser.add_argument("--json", action="store_true", help="Output full JSON report")
    args = parser.parse_args()
    code = run_gate(
        args.repo,
        args.base,
        args.head,
        db_path=Path(args.db) if args.db else None,
        strict=args.strict,
        as_json=args.json,
    )
    sys.exit(code)


if __name__ == "__main__":
    main()
