from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Callable
import networkx as nx

from app.parser.base import ParsedFile, make_stable_id
from app.parser.data_layer_parser import parse_lua_script, parse_mybatis_xml
from app.parser.java_parser import parse_java
from app.parser.python_parser import parse_python
from app.parser.scanner import ScannedFile
from app.parser.ts_vue_parser import parse_ts_js, parse_vue_sfc

CONFIDENCE_RANK = {"exact": 3, "inferred": 2, "heuristic": 1}

SEMANTIC_DOMAIN_BUCKETS: dict[str, str] = {
    # Teaching & learning core
    "course": "teaching",
    "learn": "teaching",
    "quiz": "teaching",
    "classroom": "teaching",
    "work": "teaching",
    "assignment": "teaching",
    "peer": "teaching",
    "podcast": "teaching",
    "teachingwrite": "teaching",
    # AI & Knowledge RAG
    "ai": "ai-rag",
    "rag": "ai-rag",
    "knowledge": "ai-rag",
    "stt": "ai-rag",
    "recommend": "ai-rag",
    # Analytics & reporting
    "stats": "analytics",
    "analytics": "analytics",
    "report": "analytics",
    "dashboard": "analytics",
    "achievement": "analytics",
    "export": "analytics",
    # Admin, user & ops
    "admin": "admin-ops",
    "user": "admin-ops",
    "profile": "admin-ops",
    "audit": "admin-ops",
    "alert": "admin-ops",
    "cms": "admin-ops",
    "notification": "admin-ops",
    "message": "admin-ops",
    "calendar": "admin-ops",
    "search": "admin-ops",
    # Auth & platform foundation
    "auth": "platform-auth",
    "security": "platform-auth",
    "config": "platform-core",
    "common": "platform-core",
    "storage": "platform-core",
    "bootstrap": "platform-core",
}

BOILERPLATE_CALLEES: frozenset[str] = frozenset(
    {
        "get", "set", "put", "add", "remove", "size", "length", "isEmpty", "contains", "containsKey",
        "toString", "equals", "hashCode", "valueOf", "of", "build", "builder", "stream", "map",
        "filter", "collect", "forEach", "findFirst", "orElse", "orElseThrow", "isPresent", "getOrDefault",
        "format", "trim", "split", "replace", "substring", "startsWith", "endsWith", "indexOf",
        "toLowerCase", "toUpperCase", "append", "close", "flush", "read", "write", "open",
        "info", "debug", "warn", "error", "trace", "log", "println", "print", "printf",
        "assertEquals", "assertTrue", "assertFalse", "assertNotNull", "assertNull", "verify", "when",
        "len", "str", "int", "float", "bool", "list", "dict", "set", "tuple", "range", "enumerate",
        "zip", "sorted", "min", "max", "sum", "any", "all", "isinstance", "getattr", "setattr",
        "hasattr", "super", "type", "join", "strip", "lstrip", "rstrip", "lower", "upper", "keys",
        "values", "items", "pop", "extend", "update", "clear", "copy", "dumps", "loads", "sleep",
        "push", "shift", "unshift", "slice", "splice", "reduce", "some", "every", "find", "includes",
        "then", "catch", "finally", "resolve", "reject", "stringify", "parse", "assign", "entries",
        "ref", "reactive", "computed", "watch", "onMounted", "onUnmounted", "defineProps", "defineEmits",
        "nextTick", "emit", "useRouter", "useRoute", "describe", "it", "test", "expect", "beforeEach",
        "afterEach", "vi", "fn", "mockReturnValue", "toBe", "toEqual", "toHaveBeenCalled",
    }
)


@dataclass(slots=True)
class BuiltGraph:
    nodes: list[dict[str, Any]]
    edges: list[dict[str, Any]]
    nx_graph: nx.DiGraph
    languages: dict[str, int]
    confidence_counts: dict[str, int]
    file_count: int


def parse_file(scanned: ScannedFile) -> ParsedFile:
    try:
        text = scanned.abs_path.read_text(encoding="utf-8", errors="ignore")
    except OSError as exc:
        return ParsedFile(
            file_path=scanned.rel_path,
            language=scanned.language,
            loc=0,
            errors=[str(exc)],
        )

    lang = scanned.language
    if lang == "java":
        return parse_java(scanned.rel_path, text)
    if lang == "python":
        return parse_python(scanned.rel_path, text)
    if lang == "vue":
        return parse_vue_sfc(scanned.rel_path, text)
    if lang == "xml":
        return parse_mybatis_xml(scanned.rel_path, text)
    if lang == "lua":
        return parse_lua_script(scanned.rel_path, text)
    return parse_ts_js(scanned.rel_path, text)


def _normalize_route_template(route: str | None) -> str:
    if not route:
        return ""
    r = route.strip().split("?")[0]
    if not r.startswith("/"):
        r = "/" + r
    if len(r) > 1:
        r = r.rstrip("/")
    # Normalize path params `{orderId}`, `:orderId`, `${id}` -> `{param}`
    r = re.sub(r"\{[^/}]+\}", "{param}", r)
    r = re.sub(r":([a-zA-Z_][a-zA-Z0-9_]*)", "{param}", r)
    # Collapse duplicate slashes
    r = re.sub(r"/{2,}", "/", r)
    return r.lower()


def _detect_java_base_package_prefix(file_paths: list[str]) -> str | None:
    pkg_parts_list: list[list[str]] = []
    for fp in file_paths:
        norm = fp.replace("\\", "/")
        for marker in ("src/main/java/", "src/test/java/"):
            idx = norm.find(marker)
            if idx != -1:
                after = norm[idx + len(marker) :]
                parts = after.split("/")[:-1]
                if len(parts) >= 2:
                    pkg_parts_list.append(parts)
                break
    if not pkg_parts_list:
        return None
    common = pkg_parts_list[0]
    for parts in pkg_parts_list[1:]:
        new_common = []
        for a, b in zip(common, parts):
            if a == b:
                new_common.append(a)
            else:
                break
        common = new_common
        if not common:
            break
    if len(common) >= 2:
        return "/".join(common[:3])
    return None


def _sub_bucket_for_file(top_module: str, file_path: str, java_prefix: str | None) -> str:
    norm = file_path.replace("\\", "/")
    rel = norm[len(top_module) + 1 :] if norm.startswith(f"{top_module}/") else norm

    # Java Maven/Spring src/main/java/<prefix>/<feature>
    for marker in ("src/main/java/", "src/test/java/"):
        idx = rel.find(marker)
        if idx != -1:
            after = rel[idx + len(marker) :]
            if java_prefix and after.startswith(java_prefix + "/"):
                after = after[len(java_prefix) + 1 :]
            parts = after.split("/")
            if len(parts) >= 3 and parts[0] in {"modules", "module", "domain", "biz", "feature", "features"}:
                sub = parts[1].lower()
                domain = SEMANTIC_DOMAIN_BUCKETS.get(sub)
                if domain:
                    return f"{top_module}/{domain}"
                return f"{top_module}/{parts[1]}"
            if len(parts) >= 2:
                sub = parts[0].lower()
                domain = SEMANTIC_DOMAIN_BUCKETS.get(sub)
                if domain:
                    return f"{top_module}/{domain}"
                return f"{top_module}/{parts[0]}"
            return f"{top_module}/core"

    # Frontend src/<layer> (views, api, components, stores, router, utils...)
    if rel.startswith("src/"):
        sub_parts = rel[4:].split("/")
        if len(sub_parts) >= 2:
            layer = sub_parts[0].lower()
            if layer in {"views", "pages"}:
                return f"{top_module}/views"
            if layer in {"api", "services", "store", "stores"}:
                return f"{top_module}/api-state"
            if layer in {"components", "layouts"}:
                return f"{top_module}/components"
            if layer in {"utils", "hooks", "composables", "directives", "permissions", "router"}:
                return f"{top_module}/runtime-utils"
            return f"{top_module}/{sub_parts[0]}"
        return f"{top_module}/src-root"

    parts = rel.split("/")
    if len(parts) >= 2:
        if parts[0].lower() in {"test", "tests", "e2e", "spec"}:
            return f"{top_module}/tests"
        return f"{top_module}/{parts[0]}"
    return top_module


def assign_l1_modules(parsed_files: list[ParsedFile], repo_root: Path | None = None) -> dict[str, str]:
    """
    Assign each code file to a semantically meaningful L1 architectural module:
    - Small repos (< 50 files): keep natural top-level dirs.
    - Medium/large repos: evenly decompose giant roots into domain modules (8..18 blocks)
      while preventing any `other` catch-all bucket from swallowing > 15% of files.
    """
    if not parsed_files:
        return {}

    initial: dict[str, str] = {}
    for pf in parsed_files:
        parts = pf.file_path.split("/")
        initial[pf.file_path] = parts[0] if len(parts) > 1 else "(root)"

    total_files = len(parsed_files)
    if total_files < 50:
        return initial

    module_to_files: dict[str, list[str]] = defaultdict(list)
    for fp, mod in initial.items():
        module_to_files[mod].append(fp)

    java_prefix_cache: dict[str, str | None] = {}
    split_history: set[str] = set()
    while True:
        giant_candidates = [
            (len(fps), mod)
            for mod, fps in module_to_files.items()
            if mod not in split_history
            and "/" not in mod
            and mod != "(root)"
            and (
                (len(module_to_files) < 8 and len(fps) >= 16)
                or (total_files >= 250 and len(fps) >= max(160, int(total_files * 0.28)))
            )
        ]
        if not giant_candidates:
            break
        giant_candidates.sort(reverse=True)
        _, biggest = giant_candidates[0]
        split_history.add(biggest)
        fps = module_to_files[biggest]
        if biggest not in java_prefix_cache:
            java_prefix_cache[biggest] = _detect_java_base_package_prefix(fps)
        jpref = java_prefix_cache[biggest]

        sub_groups: dict[str, list[str]] = defaultdict(list)
        for fp in fps:
            bucket = _sub_bucket_for_file(biggest, fp, jpref)
            sub_groups[bucket].append(fp)

        if len(sub_groups) >= 2:
            del module_to_files[biggest]
            if len(sub_groups) > 8:
                ordered_sub = sorted(sub_groups.items(), key=lambda kv: len(kv[1]), reverse=True)
                for bname, bfiles in ordered_sub[:7]:
                    module_to_files[bname].extend(bfiles)
                for _, bfiles in ordered_sub[7:]:
                    module_to_files[f"{biggest}/other"].extend(bfiles)
            else:
                for bname, bfiles in sub_groups.items():
                    module_to_files[bname].extend(bfiles)

    # Converge cleanly to <= 16 top-level L1 architectural blocks
    max_modules = 16
    if len(module_to_files) > max_modules:
        sorted_mods = sorted(module_to_files.items(), key=lambda kv: len(kv[1]), reverse=True)
        kept = dict(sorted_mods[: max_modules - 1])
        overflow = sorted_mods[max_modules - 1 :]
        for mod_name, fps in overflow:
            parent_key = f"{mod_name.split('/')[0]}/other" if "/" in mod_name else "other"
            kept.setdefault(parent_key, []).extend(fps)
        if len(kept) > max_modules:
            sorted_kept = sorted(kept.items(), key=lambda kv: len(kv[1]), reverse=True)
            final_kept = dict(sorted_kept[: max_modules - 1])
            for _, fps in sorted_kept[max_modules - 1 :]:
                final_kept.setdefault("other", []).extend(fps)
            module_to_files = final_kept
        else:
            module_to_files = kept

    result: dict[str, str] = {}
    for mod, fps in module_to_files.items():
        for fp in fps:
            result[fp] = mod
    return result


def _find_src_roots(file_paths: list[str]) -> list[str]:
    roots: set[str] = set()
    for fp in file_paths:
        parts = fp.split("/")
        for idx, p in enumerate(parts[:-1]):
            if p == "src":
                roots.add("/".join(parts[: idx + 1]))
    return sorted(roots, key=len, reverse=True)


def _match_js_candidate(candidate: str, file_set: set[str]) -> str | None:
    if candidate in file_set:
        return candidate
    for ext in (".ts", ".tsx", ".js", ".jsx", ".vue", ".mjs", ".cjs"):
        if f"{candidate}{ext}" in file_set:
            return f"{candidate}{ext}"
    for idx_name in ("index.ts", "index.tsx", "index.js", "index.jsx", "index.vue"):
        if f"{candidate}/{idx_name}" in file_set:
            return f"{candidate}/{idx_name}"
    return None


def _resolve_relative_js_import(
    source_file: str,
    import_module: str,
    file_set: set[str],
    stem_to_files: dict[str, list[str]],
    src_roots: list[str],
) -> str | None:
    if import_module.startswith("@/") or import_module.startswith("~/"):
        rel_after = import_module[2:]
        src_top = source_file.split("/")[0]
        ordered_roots = sorted(
            src_roots,
            key=lambda r: (0 if r.startswith(src_top) else 1, -len(r)),
        )
        for sr in ordered_roots:
            candidate = f"{sr}/{rel_after}".lstrip("/")
            found = _match_js_candidate(candidate, file_set)
            if found:
                return found
        return None

    if import_module.startswith("."):
        base_dir = PurePosixPath(source_file).parent
        raw_joined = PurePosixPath(*base_dir.parts, *PurePosixPath(import_module).parts)
        norm_parts: list[str] = []
        for part in raw_joined.parts:
            if part in {"", "."}:
                continue
            if part == "..":
                if norm_parts:
                    norm_parts.pop()
            else:
                norm_parts.append(part)
        candidate = "/".join(norm_parts)
        return _match_js_candidate(candidate, file_set)

    if import_module in stem_to_files and len(stem_to_files[import_module]) == 1:
        return stem_to_files[import_module][0]
    return None


def _resolve_python_import(
    source_file: str,
    imp_module: str,
    imp_name: str | None,
    is_relative: bool,
    py_mod_to_file: dict[str, str],
) -> str | None:
    if is_relative:
        dots = len(imp_module) - len(imp_module.lstrip("."))
        remainder = imp_module.lstrip(".")
        src_parts = PurePosixPath(source_file).parent.parts
        up = max(0, dots - 1)
        base_parts = src_parts[: len(src_parts) - up] if up <= len(src_parts) else ()
        rel_parts = [p for p in remainder.split(".") if p]
        target_mod = ".".join([*base_parts, *rel_parts])
        if target_mod in py_mod_to_file:
            return py_mod_to_file[target_mod]
        if imp_name:
            sub_mod = f"{target_mod}.{imp_name}" if target_mod else imp_name
            if sub_mod in py_mod_to_file:
                return py_mod_to_file[sub_mod]
        return None

    candidates = [imp_module]
    if imp_name and imp_name != "*":
        candidates.insert(0, f"{imp_module}.{imp_name}")

    for cand in candidates:
        if cand in py_mod_to_file:
            return py_mod_to_file[cand]
        suffix = f".{cand}"
        matches = [fp for mod, fp in py_mod_to_file.items() if mod.endswith(suffix)]
        if len(matches) == 1:
            return matches[0]
    return None


def _pick_by_arity(candidate_ids: list[str], arg_count: int, l3_nodes: dict[str, dict[str, Any]]) -> list[str]:
    if len(candidate_ids) <= 1:
        return candidate_ids
    exact_arity = [
        cid for cid in candidate_ids if l3_nodes[cid].get("metadata", {}).get("param_count") == arg_count
    ]
    return exact_arity if exact_arity else candidate_ids


def build_repository_graph(
    repo_id: str,
    scanned_files: list[ScannedFile],
    repo_root: Path | None = None,
    on_parse_progress: Callable[[int, int], None] | None = None,
) -> BuiltGraph:
    all_parsed: list[ParsedFile] = []
    languages: Counter[str] = Counter()
    total = len(scanned_files)

    for idx, sf in enumerate(scanned_files, start=1):
        pf = parse_file(sf)
        all_parsed.append(pf)
        if pf.language not in {"xml", "lua"}:
            languages[pf.language] += 1
        if on_parse_progress and (idx % 25 == 0 or idx == total):
            on_parse_progress(idx, total)

    # Separate regular source files from auxiliary data-layer files (MyBatis XML / Lua scripts)
    code_files = [pf for pf in all_parsed if pf.language not in {"xml", "lua"}]
    aux_files = [pf for pf in all_parsed if pf.language in {"xml", "lua"}]

    file_to_l1 = assign_l1_modules(code_files, repo_root)

    # Detect frontend axios/http baseURL prefixes (e.g. '/api')
    detected_api_prefixes: set[str] = {"/api"}
    for pf in code_files:
        bu = pf.metadata.get("api_base_url")
        if isinstance(bu, str) and bu.startswith("/"):
            detected_api_prefixes.add(bu.rstrip("/").lower())

    # ------------------------------------------------------------------
    # 1. Create Nodes (L1_MODULE, L2_FILE, L3_SYMBOL)
    # ------------------------------------------------------------------
    l1_nodes: dict[str, dict[str, Any]] = {}
    l2_nodes: dict[str, dict[str, Any]] = {}
    l3_nodes: dict[str, dict[str, Any]] = {}

    file_path_to_l2_id: dict[str, str] = {}
    file_path_to_l1_id: dict[str, str] = {}
    qname_to_l3_id: dict[str, str] = {}
    bare_qname_to_l3_ids: dict[str, list[str]] = defaultdict(list)
    file_to_primary_l3_id: dict[str, str] = {}

    file_set = {pf.file_path for pf in code_files}
    stem_to_files: dict[str, list[str]] = defaultdict(list)
    py_mod_to_file: dict[str, str] = {}
    java_fqn_to_file: dict[str, str] = {}
    java_pkg_to_files: dict[str, list[str]] = defaultdict(list)
    src_roots = _find_src_roots(list(file_set))

    class_name_to_l3: dict[str, list[str]] = defaultdict(list)
    file_symbol_name_to_l3: dict[tuple[str, str], str] = {}
    class_method_to_l3: dict[tuple[str, str], list[str]] = defaultdict(list)
    bare_symbol_name_to_l3: dict[str, list[str]] = defaultdict(list)
    # route_template -> list[(l3_id, http_method)]
    route_to_endpoints: dict[str, list[tuple[str, str]]] = defaultdict(list)
    interface_to_impl_classes: dict[str, list[str]] = defaultdict(list)

    l1_lang_counter: dict[str, Counter[str]] = defaultdict(Counter)
    l1_loc_counter: Counter[str] = Counter()
    l1_file_counter: Counter[str] = Counter()
    l1_test_counter: Counter[str] = Counter()
    l1_endpoint_counter: Counter[str] = Counter()

    for pf in code_files:
        l1_name = file_to_l1[pf.file_path]
        l1_id = make_stable_id(repo_id, "L1_MODULE", l1_name)
        file_path_to_l1_id[pf.file_path] = l1_id
        l1_lang_counter[l1_name][pf.language] += 1
        l1_loc_counter[l1_name] += pf.loc
        l1_file_counter[l1_name] += 1
        if pf.is_test:
            l1_test_counter[l1_name] += 1

        if l1_id not in l1_nodes:
            l1_nodes[l1_id] = {
                "id": l1_id,
                "level": "L1_MODULE",
                "kind": "module",
                "name": l1_name,
                "qualified_name": l1_name,
                "parent_id": None,
                "file_path": l1_name if l1_name != "(root)" else "",
                "language": pf.language,
                "start_line": None,
                "end_line": None,
                "loc": 0,
                "is_test": False,
                "metadata": {},
            }

        l2_id = make_stable_id(repo_id, "L2_FILE", pf.file_path)
        file_path_to_l2_id[pf.file_path] = l2_id
        fname = pf.file_path.rsplit("/", 1)[-1]
        stem = fname.rsplit(".", 1)[0]
        stem_to_files[stem].append(pf.file_path)

        if pf.language == "python" and pf.package_name:
            py_mod_to_file[pf.package_name] = pf.file_path
        elif pf.language == "java":
            if pf.package_name:
                java_pkg_to_files[pf.package_name].append(pf.file_path)
                java_fqn_to_file[f"{pf.package_name}.{stem}"] = pf.file_path

        l2_nodes[l2_id] = {
            "id": l2_id,
            "level": "L2_FILE",
            "kind": "file",
            "name": fname,
            "qualified_name": pf.file_path,
            "parent_id": l1_id,
            "file_path": pf.file_path,
            "language": pf.language,
            "start_line": 1,
            "end_line": max(1, pf.loc),
            "loc": pf.loc,
            "is_test": pf.is_test,
            "metadata": {
                "module_name": l1_name,
                "package_name": pf.package_name,
                "symbol_count": len(pf.symbols),
                "endpoint_count": sum(1 for s in pf.symbols if s.kind == "endpoint"),
                **pf.metadata,
            },
        }

        for sym in pf.symbols:
            l3_id = make_stable_id(repo_id, "L3_SYMBOL", pf.file_path, sym.qualified_name, str(sym.start_line))
            qname_to_l3_id.setdefault(sym.qualified_name, l3_id)
            bare_qname = sym.qualified_name.split("(")[0]
            bare_qname_to_l3_ids[bare_qname].append(l3_id)
            if pf.file_path not in file_to_primary_l3_id:
                file_to_primary_l3_id[pf.file_path] = l3_id

            if sym.kind == "endpoint":
                l1_endpoint_counter[l1_name] += 1
                norm_r = _normalize_route_template(sym.route)
                if norm_r:
                    route_to_endpoints[norm_r].append((l3_id, (sym.http_method or "ANY").upper()))

            raw_sym_name = sym.name.split("(")[0]
            l3_nodes[l3_id] = {
                "id": l3_id,
                "level": "L3_SYMBOL",
                "kind": sym.kind,
                "name": sym.name,
                "qualified_name": sym.qualified_name,
                "parent_id": l2_id,
                "file_path": pf.file_path,
                "language": pf.language,
                "start_line": sym.start_line,
                "end_line": sym.end_line,
                "loc": max(1, sym.end_line - sym.start_line + 1),
                "is_test": sym.is_test or pf.is_test,
                "metadata": {
                    "module_id": l1_id,
                    "module_name": l1_name,
                    "signature": sym.signature,
                    "param_count": sym.param_count,
                    "param_types": sym.param_types,
                    "annotations": sym.annotations,
                    "route": sym.route,
                    "http_method": sym.http_method,
                    "docstring": sym.docstring,
                    "parent_symbol": sym.parent_qualified,
                    "is_exported": sym.is_exported,
                    "is_transactional": sym.is_transactional,
                    "ui_events": sym.ui_events,
                },
            }

            file_symbol_name_to_l3.setdefault((pf.file_path, sym.name), l3_id)
            file_symbol_name_to_l3.setdefault((pf.file_path, raw_sym_name), l3_id)
            if sym.kind in {"class", "interface", "enum"}:
                class_name_to_l3[sym.name].append(l3_id)
                if pf.language == "java" and pf.package_name:
                    java_fqn_to_file[f"{pf.package_name}.{sym.name}"] = pf.file_path
                for iface in sym.interfaces:
                    interface_to_impl_classes[iface].append(sym.name)
                for base in sym.bases:
                    interface_to_impl_classes[base].append(sym.name)
            else:
                if sym.parent_qualified:
                    parent_simple = sym.parent_qualified.rsplit(".", 1)[-1]
                    class_method_to_l3[(parent_simple, raw_sym_name)].append(l3_id)
                bare_symbol_name_to_l3[raw_sym_name].append(l3_id)

    for l1_id, node in l1_nodes.items():
        mname = node["name"]
        langs = dict(l1_lang_counter[mname])
        primary_lang = max(langs.items(), key=lambda kv: kv[1])[0] if langs else "unknown"
        node["language"] = primary_lang
        node["loc"] = l1_loc_counter[mname]
        node["metadata"] = {
            "file_count": l1_file_counter[mname],
            "test_file_count": l1_test_counter[mname],
            "endpoint_count": l1_endpoint_counter[mname],
            "languages": langs,
        }

    # ------------------------------------------------------------------
    # 2. Resolve Imports & Edges (L2 IMPORTS + L3 INHERITS/IMPLEMENTS/CALLS/CALLS_API/CALLS_RPC)
    # ------------------------------------------------------------------
    edge_map: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    file_resolved_imports: dict[str, list[tuple[str, str | None, str | None]]] = defaultdict(list)
    file_imported_files: dict[str, set[str]] = defaultdict(set)

    def add_edge(
        level: str,
        source_id: str,
        target_id: str,
        kind: str,
        confidence: str,
        evidence_file: str | None,
        evidence_line: int | None,
        weight: int = 1,
    ) -> None:
        if source_id == target_id:
            return
        key = (level, source_id, target_id, kind)
        existing = edge_map.get(key)
        if existing is None:
            edge_map[key] = {
                "id": make_stable_id(repo_id, level, source_id, target_id, kind),
                "level": level,
                "source_id": source_id,
                "target_id": target_id,
                "kind": kind,
                "confidence": confidence,
                "weight": weight,
                "evidence_file": evidence_file,
                "evidence_line": evidence_line,
            }
        else:
            existing["weight"] += weight
            if CONFIDENCE_RANK[confidence] > CONFIDENCE_RANK[existing["confidence"]]:
                existing["confidence"] = confidence
                if evidence_file:
                    existing["evidence_file"] = evidence_file
                    existing["evidence_line"] = evidence_line

    def ensure_data_node(target_kind: str, target_name: str, evidence_file: str | None) -> str:
        norm_name = target_name.strip().lower()
        qname = f"data.{target_kind}.{norm_name}"
        nid = make_stable_id(repo_id, "L3_SYMBOL", qname)
        if nid not in l3_nodes:
            l3_nodes[nid] = {
                "id": nid,
                "level": "L3_SYMBOL",
                "kind": target_kind,  # "table" | "cache"
                "name": norm_name,
                "qualified_name": qname,
                "parent_id": None,
                "file_path": evidence_file,
                "language": "sql" if target_kind == "table" else "redis",
                "start_line": 1,
                "end_line": 1,
                "loc": 0,
                "is_test": False,
                "metadata": {
                    "module_name": "data-layer",
                    "signature": f"SQL TABLE {norm_name}" if target_kind == "table" else f"REDIS {norm_name}",
                },
            }
        return nid

    # Resolve file-level imports
    for pf in code_files:
        src_l2 = file_path_to_l2_id[pf.file_path]
        for imp in pf.imports:
            target_file: str | None = None
            if pf.language == "java":
                if imp.is_wildcard:
                    for tf in java_pkg_to_files.get(imp.module, []):
                        if tf != pf.file_path:
                            file_imported_files[pf.file_path].add(tf)
                    continue
                fqn = f"{imp.module}.{imp.imported_name}" if imp.imported_name else imp.module
                target_file = java_fqn_to_file.get(fqn)
            elif pf.language == "python":
                target_file = _resolve_python_import(
                    pf.file_path, imp.module, imp.imported_name, imp.is_relative, py_mod_to_file
                )
            else:
                target_file = _resolve_relative_js_import(
                    pf.file_path, imp.module, file_set, stem_to_files, src_roots
                )

            if target_file and target_file != pf.file_path and target_file in file_path_to_l2_id:
                file_imported_files[pf.file_path].add(target_file)
                file_resolved_imports[pf.file_path].append((target_file, imp.imported_name, imp.alias))
                add_edge("L2_FILE", src_l2, file_path_to_l2_id[target_file], "IMPORTS", "exact", pf.file_path, imp.line)

    # Resolve L3 INHERITS & IMPLEMENTS
    for pf in code_files:
        imported_files = file_imported_files.get(pf.file_path, set())
        same_pkg_files = set(java_pkg_to_files.get(pf.package_name or "", [])) if pf.language == "java" else set()
        for sym in pf.symbols:
            src_l3 = qname_to_l3_id.get(sym.qualified_name)
            if not src_l3:
                continue
            for rel_kind, targets in (("INHERITS", sym.bases), ("IMPLEMENTS", sym.interfaces)):
                for target_cls in targets:
                    cands = class_name_to_l3.get(target_cls, [])
                    if not cands:
                        continue
                    exact_hits = [
                        cid
                        for cid in cands
                        if l3_nodes[cid]["file_path"] in imported_files
                        or l3_nodes[cid]["file_path"] in same_pkg_files
                        or l3_nodes[cid]["file_path"] == pf.file_path
                    ]
                    if exact_hits:
                        for tid in exact_hits:
                            add_edge("L3_SYMBOL", src_l3, tid, rel_kind, "exact", pf.file_path, sym.start_line)
                    elif len(cands) == 1:
                        add_edge("L3_SYMBOL", src_l3, cands[0], rel_kind, "inferred", pf.file_path, sym.start_line)

    lower_class_map: dict[str, list[str]] = defaultdict(list)
    for cname in class_name_to_l3:
        lower_class_map[cname.lower()].append(cname)

    def _match_route_endpoints(url_path: str, http_method: str) -> list[str]:
        norm_url = _normalize_route_template(url_path)
        if not norm_url or len(norm_url) < 3:
            return []
        candidates_to_try = [norm_url]
        for pref in detected_api_prefixes:
            if not norm_url.startswith(pref + "/"):
                candidates_to_try.append(f"{pref}{norm_url}")
            else:
                stripped = norm_url[len(pref) :]
                if stripped.startswith("/"):
                    candidates_to_try.append(stripped)

        matched: list[str] = []
        for cand in candidates_to_try:
            ep_list = route_to_endpoints.get(cand, [])
            if ep_list:
                for ep_id, ep_method in ep_list:
                    if http_method == "ANY" or ep_method == "ANY" or ep_method == http_method:
                        matched.append(ep_id)
                if matched:
                    return matched[:3]
                # Fallback ignoring method if path matched exactly
                return [ep_id for ep_id, _ in ep_list[:2]]

        # Secondary suffix match for multi-segment routes (>= 2 segments)
        if norm_url.count("/") >= 2:
            for route_key, ep_list in route_to_endpoints.items():
                if route_key.count("/") >= 2 and (route_key.endswith(norm_url) or norm_url.endswith(route_key)):
                    for ep_id, ep_method in ep_list:
                        if http_method == "ANY" or ep_method == "ANY" or ep_method == http_method:
                            matched.append(ep_id)
            if matched:
                return matched[:2]
        return []

    # Resolve L3 CALLS, CALLS_RPC, CALLS_API, and inline data_ops
    for pf in code_files:
        imported_files = file_imported_files.get(pf.file_path, set())
        imp_alias_to_file: dict[str, tuple[str, str | None]] = {}
        imp_symbol_to_file: dict[str, str] = {}
        for tf, imp_name, alias in file_resolved_imports.get(pf.file_path, []):
            if alias:
                imp_alias_to_file[alias] = (tf, imp_name)
            if imp_name and imp_name not in {"*", "default"}:
                imp_symbol_to_file[alias or imp_name] = tf

        default_caller = file_to_primary_l3_id.get(pf.file_path)

        for call in pf.calls:
            callee = call.callee_name
            if not callee or callee in BOILERPLATE_CALLEES:
                continue
            src_l3 = qname_to_l3_id.get(call.caller_qualified) or default_caller
            if not src_l3:
                continue

            resolved_targets: list[tuple[str, str, str]] = []  # (target_l3_id, edge_kind, confidence)
            call_edge_kind = "CALLS_RPC" if call.is_rpc else "CALLS"

            # Strategy 1: Same-file call
            if not call.receiver or call.receiver in {"this", "self", "cls"}:
                parent_sym = l3_nodes[src_l3].get("metadata", {}).get("parent_symbol")
                if parent_sym:
                    p_simple = str(parent_sym).rsplit(".", 1)[-1]
                    same_cls_cands = _pick_by_arity(
                        [cid for cid in class_method_to_l3.get((p_simple, callee), []) if cid != src_l3],
                        call.arg_count,
                        l3_nodes,
                    )
                    for cid in same_cls_cands[:2]:
                        resolved_targets.append((cid, "CALLS", "exact"))
                if not resolved_targets:
                    same_file_target = file_symbol_name_to_l3.get((pf.file_path, callee))
                    if same_file_target and same_file_target != src_l3:
                        resolved_targets.append((same_file_target, "CALLS", "exact"))

            # Strategy 2: Directly imported symbol call
            if not resolved_targets and not call.receiver and callee in imp_symbol_to_file:
                tf = imp_symbol_to_file[callee]
                tid = file_symbol_name_to_l3.get((tf, callee))
                if tid:
                    resolved_targets.append((tid, "CALLS", "exact"))

            # Strategy 3: Namespace/default import call (e.g. `assistantApi.streamTurn()`)
            if not resolved_targets and call.receiver:
                recv_root = call.receiver.removeprefix("this.").removeprefix("self.").split(".")[0]
                if recv_root in imp_alias_to_file:
                    tf, _ = imp_alias_to_file[recv_root]
                    tid = file_symbol_name_to_l3.get((tf, callee))
                    if tid:
                        resolved_targets.append((tid, "CALLS", "exact"))

            # Strategy 4: Declared receiver_type (Java field/param/local or Python typed var + Spring/Dubbo Impl penetration)
            if not resolved_targets and call.receiver_type:
                rtype = call.receiver_type
                direct_hits = _pick_by_arity(class_method_to_l3.get((rtype, callee), []), call.arg_count, l3_nodes)
                for tid in direct_hits[:2]:
                    tf = l3_nodes[tid]["file_path"]
                    conf = "exact" if (tf in imported_files or tf == pf.file_path) else "inferred"
                    resolved_targets.append((tid, call_edge_kind, conf))
                impl_classes = set(interface_to_impl_classes.get(rtype, []))
                if f"{rtype}Impl" in class_name_to_l3:
                    impl_classes.add(f"{rtype}Impl")
                for impl_cls in impl_classes:
                    impl_hits = _pick_by_arity(class_method_to_l3.get((impl_cls, callee), []), call.arg_count, l3_nodes)
                    for tid in impl_hits[:2]:
                        resolved_targets.append((tid, call_edge_kind, "inferred"))

            # Strategy 5: Receiver variable naming convention
            if not resolved_targets and call.receiver:
                clean_recv = call.receiver.removeprefix("this.").removeprefix("self.").split(".")[-1]
                matched_classes = lower_class_map.get(clean_recv.lower(), [])
                for mc in matched_classes:
                    for tid in _pick_by_arity(class_method_to_l3.get((mc, callee), []), call.arg_count, l3_nodes)[:2]:
                        resolved_targets.append((tid, call_edge_kind, "inferred"))
                    for impl_cls in interface_to_impl_classes.get(mc, []):
                        for tid in _pick_by_arity(class_method_to_l3.get((impl_cls, callee), []), call.arg_count, l3_nodes)[:2]:
                            resolved_targets.append((tid, call_edge_kind, "inferred"))
                    if f"{mc}Impl" in class_name_to_l3:
                        for tid in _pick_by_arity(class_method_to_l3.get((f"{mc}Impl", callee), []), call.arg_count, l3_nodes)[:2]:
                            resolved_targets.append((tid, call_edge_kind, "inferred"))

            # Strategy 6: Target inside directly imported files
            if not resolved_targets and imported_files:
                imp_hits = [
                    file_symbol_name_to_l3[(tf, callee)]
                    for tf in imported_files
                    if (tf, callee) in file_symbol_name_to_l3
                ]
                if len(imp_hits) == 1:
                    resolved_targets.append((imp_hits[0], "CALLS", "exact"))
                elif 1 < len(imp_hits) <= 3:
                    for tid in imp_hits:
                        resolved_targets.append((tid, "CALLS", "inferred"))

            # Strategy 7: Bounded repo-wide symbol name match
            if not resolved_targets:
                all_cands = _pick_by_arity(
                    [tid for tid in bare_symbol_name_to_l3.get(callee, []) if tid != src_l3],
                    call.arg_count,
                    l3_nodes,
                )
                if len(all_cands) == 1:
                    t_mod = l3_nodes[all_cands[0]]["metadata"].get("module_id")
                    s_mod = l3_nodes[src_l3]["metadata"].get("module_id")
                    resolved_targets.append((all_cands[0], "CALLS", "inferred" if t_mod == s_mod else "heuristic"))
                elif 2 <= len(all_cands) <= 4:
                    for tid in all_cands[:3]:
                        resolved_targets.append((tid, "CALLS", "heuristic"))

            for tid, ekind, conf in resolved_targets:
                add_edge("L3_SYMBOL", src_l3, tid, ekind, conf, pf.file_path, call.line)

        # Cross-stack HTTP contract stitching (CALLS_API) + dangling API capture for X-Ray
        dangling_apis: list[dict[str, Any]] = []
        for uref in pf.url_references:
            src_l3 = qname_to_l3_id.get(uref.caller_qualified) or default_caller
            if not src_l3:
                continue
            ep_hits = _match_route_endpoints(uref.url_path, uref.http_method)
            if ep_hits:
                for ep_id in ep_hits:
                    if l3_nodes[ep_id]["file_path"] != pf.file_path:
                        add_edge("L3_SYMBOL", src_l3, ep_id, "CALLS_API", "exact", pf.file_path, uref.line)
            elif pf.language in {"javascript", "typescript", "vue"} and not pf.is_test:
                # Track unmatched frontend API paths (skip dynamic template-only roots)
                norm_u = _normalize_route_template(uref.url_path)
                if norm_u.count("/") >= 2 and not norm_u.startswith("/{param}"):
                    dangling_apis.append(
                        {
                            "url": uref.url_path,
                            "http_method": uref.http_method,
                            "line": uref.line,
                            "caller_id": src_l3,
                        }
                    )
        if dangling_apis:
            l2_nodes[file_path_to_l2_id[pf.file_path]]["metadata"]["dangling_apis"] = dangling_apis[:15]

        # Attach inline Java / Python data_ops (SQL tables & Redis keys)
        for dop in pf.data_ops:
            src_l3 = qname_to_l3_id.get(dop.caller_qualified) or default_caller
            if not src_l3:
                continue
            data_nid = ensure_data_node(dop.target_kind, dop.target_name, dop.evidence_file or pf.file_path)
            add_edge("L3_SYMBOL", src_l3, data_nid, dop.op, "exact", dop.evidence_file or pf.file_path, dop.line)

    # Stitch MyBatis XML & Lua script data_ops onto their corresponding Java Mapper / Service symbols!
    for aux in aux_files:
        for dop in aux.data_ops:
            if aux.language == "xml":
                # Match exact FQN `com.healthboot.dao.OrderDao.add` or bare class+method `(OrderDao, add)`
                target_callers = bare_qname_to_l3_ids.get(dop.caller_qualified, [])
                if not target_callers and "." in dop.caller_qualified:
                    parts = dop.caller_qualified.rsplit(".", 2)
                    if len(parts) >= 2:
                        cls_simple, meth = parts[-2], parts[-1]
                        target_callers = class_method_to_l3.get((cls_simple, meth), [])
                if not target_callers and aux.package_name:
                    cls_simple = aux.package_name.rsplit(".", 1)[-1]
                    target_callers = class_name_to_l3.get(cls_simple, [])
                if target_callers:
                    data_nid = ensure_data_node(dop.target_kind, dop.target_name, dop.evidence_file)
                    for cid in target_callers[:2]:
                        add_edge("L3_SYMBOL", cid, data_nid, dop.op, "exact", dop.evidence_file, dop.line)
            elif aux.language == "lua":
                # Create cache node for Lua script and connect any Java symbol mentioning it
                ensure_data_node("cache", dop.target_name, dop.evidence_file)

    # ------------------------------------------------------------------
    # 2b. V1.0 Implicit Framework Control-Flow Stitching
    #     (@Scheduled, @Async, @EventListener, @Aspect AOP, Outbox/MQ)
    # ------------------------------------------------------------------
    scheduled_ids: list[str] = []
    async_ids: set[str] = set()
    event_listeners: list[tuple[str, list[str]]] = []
    aspect_advices: list[tuple[str, list[str]]] = []
    annotation_targets: dict[str, list[str]] = defaultdict(list)
    outbox_writers: list[str] = []
    outbox_relays: list[str] = []
    table_writers: dict[str, list[str]] = defaultdict(list)

    for e in list(edge_map.values()):
        if e["level"] == "L3_SYMBOL" and e["kind"] == "WRITES":
            tn = l3_nodes.get(e["target_id"])
            if tn and tn["kind"] == "table":
                table_writers[tn["name"]].append(e["source_id"])
                if "outbox" in tn["name"].lower():
                    outbox_writers.append(e["source_id"])

    for nid, n in l3_nodes.items():
        if n["kind"] in {"table", "cache"} or n.get("is_test"):
            continue
        anns = [str(a) for a in n.get("metadata", {}).get("annotations", [])]
        ann_str = " ".join(anns)
        name_low = n["name"].lower()
        fp_low = (n.get("file_path") or "").lower()

        for a in anns:
            m_a = re.match(r"@(\w+)", a.strip())
            if m_a:
                aname = m_a.group(1)
                if aname not in {"Override", "Autowired", "Resource", "Service", "Component", "RestController", "Controller", "Repository", "RequestMapping", "GetMapping", "PostMapping", "PutMapping", "DeleteMapping"}:
                    annotation_targets[aname].append(nid)

        if "@Scheduled" in ann_str or "reconcil" in name_low or "reconcil" in fp_low:
            if n["kind"] in {"method", "function"}:
                scheduled_ids.append(nid)
                n["metadata"]["framework_role"] = "scheduled"
        if "@Async" in ann_str:
            async_ids.add(nid)
            n["metadata"]["framework_role"] = "async"
        if "@EventListener" in ann_str or "@TransactionalEventListener" in ann_str or "@RabbitListener" in ann_str or "@KafkaListener" in ann_str:
            p_types = [str(p) for p in n.get("metadata", {}).get("param_types", [])]
            event_listeners.append((nid, p_types))
            n["metadata"]["framework_role"] = "event_listener"
        if any(tag in ann_str for tag in ("@Around", "@Before", "@After", "@AfterReturning", "@AfterThrowing")):
            ann_targets = re.findall(r"@annotation\s*\(\s*([A-Za-z0-9_.]+)\s*\)", ann_str)
            aspect_advices.append((nid, [t.rsplit(".", 1)[-1] for t in ann_targets]))
            n["metadata"]["framework_role"] = "aop_aspect"
        if "outbox" in fp_low or "outbox" in name_low:
            if any(k in name_low for k in ("process", "poll", "dispatch", "relay", "drain", "retry", "consume")):
                outbox_relays.append(nid)
                n["metadata"]["framework_role"] = "outbox_relay"
            elif any(k in name_low for k in ("enqueue", "record", "save", "insert", "append", "create")):
                outbox_writers.append(nid)

    # 1) ASYNC_DISPATCH: upgrade/tag calls into @Async methods
    if async_ids:
        for e in list(edge_map.values()):
            if e["level"] == "L3_SYMBOL" and e["target_id"] in async_ids and e["kind"] == "CALLS":
                e["kind"] = "ASYNC_DISPATCH"

    # 2) PUBLISHES_EVENT: methods calling publishEvent / sendMessage -> @EventListener / MQ listeners
    if event_listeners:
        for pf in code_files:
            for call in pf.calls:
                if call.callee_name in {"publishEvent", "publish", "convertAndSend", "send"}:
                    src_l3 = qname_to_l3_id.get(call.caller_qualified)
                    if not src_l3:
                        continue
                    for lis_id, _ptypes in event_listeners[:6]:
                        if lis_id != src_l3:
                            add_edge("L3_SYMBOL", src_l3, lis_id, "PUBLISHES_EVENT", "inferred", pf.file_path, call.line)

    # 3) AOP_INTERCEPTS: @Aspect advice -> methods carrying target @annotation(Xxx)
    for adv_id, target_anns in aspect_advices:
        adv_node = l3_nodes[adv_id]
        for tan in target_anns:
            for tgt_id in annotation_targets.get(tan, [])[:12]:
                if tgt_id != adv_id:
                    add_edge("L3_SYMBOL", adv_id, tgt_id, "AOP_INTERCEPTS", "exact", adv_node.get("file_path"), adv_node.get("start_line") or 1)

    # 4) OUTBOX_RELAYS: Outbox writers -> Outbox relay/poller methods
    outbox_writers_uniq = list(dict.fromkeys(outbox_writers))
    outbox_relays_uniq = list(dict.fromkeys(outbox_relays))
    for ow in outbox_writers_uniq[:10]:
        for orel in outbox_relays_uniq[:4]:
            if ow != orel:
                own = l3_nodes[ow]
                add_edge("L3_SYMBOL", ow, orel, "OUTBOX_RELAYS", "inferred", own.get("file_path"), own.get("start_line") or 1)

    # 5) SCHEDULES_RECONCILE: @Scheduled / reconciler methods linked to core writers touching the same table/cache
    if scheduled_ids:
        node_to_tables: dict[str, set[str]] = defaultdict(set)
        for e in list(edge_map.values()):
            if e["level"] == "L3_SYMBOL" and e["kind"] in {"READS", "WRITES"}:
                tn = l3_nodes.get(e["target_id"])
                if tn and tn["kind"] in {"table", "cache"}:
                    node_to_tables[e["source_id"]].add(tn["name"])
        for sch_id in scheduled_ids[:12]:
            sch_node = l3_nodes[sch_id]
            sch_tables = node_to_tables.get(sch_id, set())
            # Also inspect 1-hop callees of scheduled method for table touches
            if not sch_tables:
                for e in list(edge_map.values()):
                    if e["level"] == "L3_SYMBOL" and e["source_id"] == sch_id:
                        sch_tables |= node_to_tables.get(e["target_id"], set())
            linked = 0
            for tbl in sch_tables:
                for w_id in table_writers.get(tbl, []):
                    if w_id != sch_id and l3_nodes[w_id].get("file_path") != sch_node.get("file_path") and linked < 3:
                        add_edge("L3_SYMBOL", sch_id, w_id, "SCHEDULES_RECONCILE", "inferred", sch_node.get("file_path"), sch_node.get("start_line") or 1)
                        linked += 1

    # ------------------------------------------------------------------
    # 3. Propagate L3 -> L2 file edges, then aggregate L2 -> L1 module edges
    # ------------------------------------------------------------------
    l3_edges_snapshot = [e for e in edge_map.values() if e["level"] == "L3_SYMBOL"]
    for e in l3_edges_snapshot:
        s_node = l3_nodes.get(e["source_id"])
        t_node = l3_nodes.get(e["target_id"])
        if not s_node or not t_node:
            continue
        s_l2 = s_node["parent_id"]
        t_l2 = t_node["parent_id"]
        if s_l2 and t_l2 and s_l2 != t_l2:
            add_edge(
                "L2_FILE",
                s_l2,
                t_l2,
                e["kind"],
                e["confidence"],
                e["evidence_file"],
                e["evidence_line"],
                weight=e["weight"],
            )

    l2_edges_snapshot = [e for e in edge_map.values() if e["level"] == "L2_FILE"]
    for e in l2_edges_snapshot:
        s_file = l2_nodes.get(e["source_id"])
        t_file = l2_nodes.get(e["target_id"])
        if not s_file or not t_file:
            continue
        s_l1 = s_file["parent_id"]
        t_l1 = t_file["parent_id"]
        if s_l1 and t_l1 and s_l1 != t_l1:
            add_edge(
                "L1_MODULE",
                s_l1,
                t_l1,
                "AGGREGATES",
                e["confidence"],
                e["evidence_file"],
                e["evidence_line"],
                weight=e["weight"],
            )

    # ------------------------------------------------------------------
    # 4. Build NetworkX DiGraph & compute degree stats
    # ------------------------------------------------------------------
    all_nodes = [*l1_nodes.values(), *l2_nodes.values(), *l3_nodes.values()]
    all_edges = list(edge_map.values())

    nx_graph = nx.DiGraph()
    for n in all_nodes:
        nx_graph.add_node(n["id"], **n)
    for e in all_edges:
        nx_graph.add_edge(e["source_id"], e["target_id"], **e)

    in_deg: Counter[str] = Counter()
    out_deg: Counter[str] = Counter()
    conf_counts: Counter[str] = Counter()
    for e in all_edges:
        conf_counts[e["confidence"]] += 1
        if e["confidence"] != "heuristic":
            out_deg[e["source_id"]] += 1
            in_deg[e["target_id"]] += 1

    for n in all_nodes:
        n["metadata"]["in_degree"] = in_deg[n["id"]]
        n["metadata"]["out_degree"] = out_deg[n["id"]]

    return BuiltGraph(
        nodes=all_nodes,
        edges=all_edges,
        nx_graph=nx_graph,
        languages=dict(languages),
        confidence_counts={
            "exact": conf_counts.get("exact", 0),
            "inferred": conf_counts.get("inferred", 0),
            "heuristic": conf_counts.get("heuristic", 0),
        },
        file_count=len(code_files),
    )
