from __future__ import annotations

import re
from tree_sitter import Node

from app.parser.base import ParsedFile, RawCall, RawImport, RawSymbol, RawUrlRef, get_ts_parser
from app.parser.scanner import is_test_file

SCRIPT_TAG_RE = re.compile(
    r"(<script\b[^>]*>)(.*?)</script>",
    flags=re.IGNORECASE | re.DOTALL,
)
TEMPLATE_TAG_RE = re.compile(
    r"<template\b[^>]*>(.*?)</template>",
    flags=re.IGNORECASE | re.DOTALL,
)
VUE_EVENT_RE = re.compile(r"""@(click|submit|change|input|keyup)(?:\.[a-z]+)*\s*=\s*["']\s*([a-zA-Z_$][\w$]*)""")
HTML_COMMENT_RE = re.compile(r"<!--.*?-->", flags=re.DOTALL)

HTTP_CLIENT_RECEIVERS = {"http", "request", "axios", "api", "client", "service", "apiClient"}
HTTP_METHOD_NAMES = {"get", "post", "put", "delete", "patch"}
ANY_URL_LIT_RE = re.compile(r"""['"`]((?:https?://[^/\s'"`]+)?/[a-zA-Z0-9_\-./${}:]+)['"`]""")
FETCH_METHOD_RE = re.compile(r"""method\s*:\s*['"`](GET|POST|PUT|DELETE|PATCH)['"`]""", flags=re.IGNORECASE)
BASE_URL_RE = re.compile(r"""baseURL\s*:\s*['"`](/[^'"`]+)['"`]""")


def _get_ts_parser(lang_key: str):
    return get_ts_parser(lang_key)


def _text(node: Node | None, src: bytes) -> str:
    if node is None:
        return ""
    return src[node.start_byte : node.end_byte].decode("utf-8", errors="ignore")


def _strip_quotes(s: str) -> str:
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in {"'", '"', "`"}:
        return s[1:-1]
    return s


def _module_prefix(file_path: str) -> str:
    p = file_path.replace("\\", "/")
    for ext in (".tsx", ".ts", ".jsx", ".js", ".mjs", ".cjs", ".vue"):
        if p.endswith(ext):
            p = p[: -len(ext)]
            break
    return p


def _extract_leading_comment(lines: list[str], start_line: int) -> str:
    idx = start_line - 2
    collected: list[str] = []
    in_block = False
    while idx >= 0 and len(collected) < 5:
        line = lines[idx].strip()
        if not line:
            if collected:
                break
            idx -= 1
            continue
        if line.startswith("//"):
            collected.append(line.lstrip("/ "))
            idx -= 1
        elif line.endswith("*/"):
            in_block = True
            cleaned = line.removesuffix("*/").removeprefix("/**").removeprefix("/*").lstrip("* ").strip()
            if cleaned:
                collected.append(cleaned)
            if line.startswith("/*"):
                break
            idx -= 1
        elif in_block:
            cleaned = line.removeprefix("/**").removeprefix("/*").lstrip("* ").strip()
            if cleaned and not cleaned.startswith("@"):
                collected.append(cleaned)
            if line.startswith("/*"):
                break
            idx -= 1
        else:
            break
    collected.reverse()
    return " ".join(collected)[:240]


def _count_params(params_node: Node | None) -> int:
    if params_node is None:
        return 0
    return sum(
        1
        for c in params_node.named_children
        if c.type in {"required_parameter", "optional_parameter", "rest_pattern", "identifier", "assignment_pattern", "object_pattern", "array_pattern"}
    )


def _normalize_url_literal(raw_url: str) -> str | None:
    path_only = re.sub(r"^https?://[^/]+", "", raw_url).split("?")[0]
    if not path_only.startswith("/") or len(path_only) < 3:
        return None
    # Skip static asset paths
    if any(path_only.lower().endswith(ext) for ext in (".png", ".jpg", ".svg", ".css", ".ico", ".woff", ".js", ".vue")):
        return None
    path_only = re.sub(r"\$\{([^}]+)\}", r"{\1}", path_only)
    return path_only


def _walk_calls(
    node: Node,
    src: bytes,
    caller_qualified: str,
    line_offset: int,
    calls: list[RawCall],
    url_refs: list[RawUrlRef],
) -> None:
    stack = [node]
    while stack:
        cur = stack.pop()
        ctype = cur.type
        if ctype == "call_expression":
            fn = cur.child_by_field_name("function")
            args = cur.child_by_field_name("arguments")
            line = cur.start_point.row + 1 + line_offset
            arg_count = sum(1 for c in args.named_children) if args is not None else 0

            receiver: str | None = None
            callee = ""
            if fn is not None:
                if fn.type == "member_expression":
                    obj = fn.child_by_field_name("object")
                    prop = fn.child_by_field_name("property")
                    receiver = _text(obj, src) if obj is not None else None
                    callee = _text(prop, src) if prop is not None else ""
                    if callee:
                        calls.append(
                            RawCall(
                                caller_qualified=caller_qualified,
                                callee_name=callee,
                                receiver=receiver,
                                receiver_type=None,
                                line=line,
                                arg_count=arg_count,
                            )
                        )
                elif fn.type == "identifier":
                    callee = _text(fn, src)
                    calls.append(
                        RawCall(
                            caller_qualified=caller_qualified,
                            callee_name=callee,
                            receiver=None,
                            receiver_type=None,
                            line=line,
                            arg_count=arg_count,
                        )
                    )

            if args is not None:
                args_txt = _text(args, src)
                recv_root = (receiver or "").split(".")[-1]
                is_http_client_call = (
                    (recv_root in HTTP_CLIENT_RECEIVERS and callee.lower() in HTTP_METHOD_NAMES)
                    or callee.lower() in {"fetch", "request", "axios"}
                    or callee.lower().endswith("request")
                )
                if is_http_client_call:
                    http_method = callee.upper() if callee.lower() in HTTP_METHOD_NAMES else "ANY"
                    if http_method == "ANY":
                        mm = FETCH_METHOD_RE.search(args_txt)
                        if mm:
                            http_method = mm.group(1).upper()
                    first_arg_txt = _text(args.named_children[0], src) if args.named_children else args_txt
                    for um in ANY_URL_LIT_RE.finditer(first_arg_txt):
                        norm = _normalize_url_literal(um.group(1))
                        if norm:
                            url_refs.append(
                                RawUrlRef(
                                    caller_qualified=caller_qualified,
                                    url_path=norm,
                                    http_method=http_method,
                                    line=line,
                                )
                            )
                            break
                elif "/api/" in args_txt or "/order/" in args_txt or "/booking/" in args_txt:
                    for um in ANY_URL_LIT_RE.finditer(args_txt):
                        norm = _normalize_url_literal(um.group(1))
                        if norm and any(norm.startswith(p) for p in ("/api/", "/order/", "/booking/", "/auth/", "/ai/")):
                            url_refs.append(
                                RawUrlRef(
                                    caller_qualified=caller_qualified,
                                    url_path=norm,
                                    http_method="ANY",
                                    line=line,
                                )
                            )

        for child in reversed(cur.children):
            stack.append(child)


def _parse_script_chunk(
    parsed: ParsedFile,
    script_text: str,
    ts_lang_key: str,
    line_offset: int,
    full_lines: list[str],
    ui_event_handlers: dict[str, list[str]] | None = None,
) -> None:
    src = script_text.encode("utf-8", errors="ignore")
    parser = _get_ts_parser(ts_lang_key)
    tree = parser.parse(src)
    root = tree.root_node
    mod_prefix = _module_prefix(parsed.file_path)

    bm = BASE_URL_RE.search(script_text)
    if bm:
        parsed.metadata["api_base_url"] = bm.group(1)

    def handle_import(imp_node: Node) -> None:
        source_node = imp_node.child_by_field_name("source")
        if source_node is None:
            return
        mod = _strip_quotes(_text(source_node, src))
        line = imp_node.start_point.row + 1 + line_offset
        is_rel = mod.startswith(".") or mod.startswith("@/") or mod.startswith("~/")
        added = False

        for child in imp_node.children:
            if child.type == "import_clause":
                for sub in child.children:
                    if sub.type == "identifier":
                        added = True
                        parsed.imports.append(
                            RawImport(
                                module=mod,
                                imported_name="default",
                                alias=_text(sub, src),
                                line=line,
                                is_relative=is_rel,
                            )
                        )
                    elif sub.type == "namespace_import":
                        for ns in sub.named_children:
                            if ns.type == "identifier":
                                added = True
                                parsed.imports.append(
                                    RawImport(
                                        module=mod,
                                        imported_name="*",
                                        alias=_text(ns, src),
                                        line=line,
                                        is_wildcard=True,
                                        is_relative=is_rel,
                                    )
                                )
                    elif sub.type == "named_imports":
                        for spec in sub.named_children:
                            if spec.type == "import_specifier":
                                name_n = spec.child_by_field_name("name")
                                alias_n = spec.child_by_field_name("alias")
                                if name_n is not None:
                                    added = True
                                    parsed.imports.append(
                                        RawImport(
                                            module=mod,
                                            imported_name=_text(name_n, src),
                                            alias=_text(alias_n, src) if alias_n is not None else None,
                                            line=line,
                                            is_relative=is_rel,
                                        )
                                    )
        if not added:
            parsed.imports.append(RawImport(module=mod, line=line, is_relative=is_rel))

    def handle_function_node(
        fn_node: Node,
        name: str,
        parent_qname: str | None,
        is_exported: bool,
        kind: str = "function",
        outer_node: Node | None = None,
    ) -> None:
        anchor_node = outer_node or fn_node
        start_line = anchor_node.start_point.row + 1 + line_offset
        end_line = anchor_node.end_point.row + 1 + line_offset
        qname = f"{parent_qname}.{name}" if parent_qname else f"{mod_prefix}.{name}"
        params = fn_node.child_by_field_name("parameters")
        pcount = _count_params(params)
        events = (ui_event_handlers or {}).get(name, [])
        parsed.symbols.append(
            RawSymbol(
                kind=kind,
                name=name,
                qualified_name=qname,
                start_line=start_line,
                end_line=end_line,
                parent_qualified=parent_qname,
                signature=f"function {name}({pcount} params)",
                param_count=pcount,
                docstring=_extract_leading_comment(full_lines, start_line),
                is_test=parsed.is_test,
                is_exported=is_exported,
                ui_events=events,
            )
        )
        body = fn_node.child_by_field_name("body")
        if body is not None:
            _walk_calls(body, src, qname, line_offset, parsed.calls, parsed.url_references)

    def handle_class(cls_node: Node, is_exported: bool) -> None:
        name_node = cls_node.child_by_field_name("name")
        if name_node is None:
            return
        cls_name = _text(name_node, src)
        qname = f"{mod_prefix}.{cls_name}"
        start_line = cls_node.start_point.row + 1 + line_offset
        end_line = cls_node.end_point.row + 1 + line_offset
        bases: list[str] = []
        interfaces: list[str] = []
        for ch in cls_node.children:
            if ch.type == "class_heritage":
                for clause in ch.children:
                    if clause.type == "extends_clause":
                        for item in clause.named_children:
                            bases.append(_text(item, src).split("<")[0].split(".")[-1])
                    elif clause.type == "implements_clause":
                        for item in clause.named_children:
                            interfaces.append(_text(item, src).split("<")[0].split(".")[-1])
        parsed.symbols.append(
            RawSymbol(
                kind="class",
                name=cls_name,
                qualified_name=qname,
                start_line=start_line,
                end_line=end_line,
                signature=f"class {cls_name}",
                bases=bases,
                interfaces=interfaces,
                docstring=_extract_leading_comment(full_lines, start_line),
                is_test=parsed.is_test,
                is_exported=is_exported,
            )
        )
        body = cls_node.child_by_field_name("body")
        if body is not None:
            for item in body.named_children:
                if item.type == "method_definition":
                    m_name_n = item.child_by_field_name("name")
                    if m_name_n is not None:
                        handle_function_node(item, _text(m_name_n, src), qname, is_exported, kind="method")

    def handle_variable_decl(decl_node: Node, is_exported: bool) -> None:
        for child in decl_node.named_children:
            if child.type != "variable_declarator":
                continue
            name_n = child.child_by_field_name("name")
            val_n = child.child_by_field_name("value")
            if name_n is None or val_n is None:
                continue
            var_name = _text(name_n, src)
            if val_n.type in {"arrow_function", "function_expression", "function"}:
                handle_function_node(val_n, var_name, None, is_exported, kind="function", outer_node=decl_node)
            elif val_n.type == "call_expression":
                fn = val_n.child_by_field_name("function")
                args = val_n.child_by_field_name("arguments")
                if fn is not None and _text(fn, src) == "require" and args is not None and args.named_children:
                    mod = _strip_quotes(_text(args.named_children[0], src))
                    parsed.imports.append(
                        RawImport(
                            module=mod,
                            imported_name="default",
                            alias=var_name,
                            line=decl_node.start_point.row + 1 + line_offset,
                            is_relative=mod.startswith("."),
                        )
                    )
                else:
                    _walk_calls(val_n, src, mod_prefix, line_offset, parsed.calls, parsed.url_references)
            elif val_n.type == "object":
                obj_qname = f"{mod_prefix}.{var_name}"
                has_methods = any(prop.type in {"method_definition", "pair"} for prop in val_n.named_children)
                if has_methods and is_exported:
                    start_line = decl_node.start_point.row + 1 + line_offset
                    end_line = decl_node.end_point.row + 1 + line_offset
                    parsed.symbols.append(
                        RawSymbol(
                            kind="class",
                            name=var_name,
                            qualified_name=obj_qname,
                            start_line=start_line,
                            end_line=end_line,
                            signature=f"const {var_name}",
                            docstring=_extract_leading_comment(full_lines, start_line),
                            is_test=parsed.is_test,
                            is_exported=True,
                        )
                    )
                    for prop in val_n.named_children:
                        if prop.type == "method_definition":
                            pn = prop.child_by_field_name("name")
                            if pn is not None:
                                handle_function_node(prop, _text(pn, src), obj_qname, True, kind="method")
                        elif prop.type == "pair":
                            kn = prop.child_by_field_name("key")
                            vn = prop.child_by_field_name("value")
                            if kn is not None and vn is not None and vn.type in {"arrow_function", "function_expression", "function"}:
                                handle_function_node(vn, _text(kn, src), obj_qname, True, kind="method", outer_node=prop)

    def handle_statement(stmt: Node, is_exported: bool = False) -> None:
        st = stmt.type
        if st == "import_statement":
            handle_import(stmt)
        elif st == "export_statement":
            src_n = stmt.child_by_field_name("source")
            if src_n is not None:
                mod = _strip_quotes(_text(src_n, src))
                parsed.imports.append(
                    RawImport(
                        module=mod,
                        line=stmt.start_point.row + 1 + line_offset,
                        is_relative=mod.startswith(".") or mod.startswith("@/"),
                    )
                )
            decl = stmt.child_by_field_name("declaration")
            if decl is not None:
                handle_statement(decl, is_exported=True)
            else:
                for ch in stmt.named_children:
                    if ch.type in {"function_declaration", "class_declaration", "interface_declaration", "lexical_declaration", "variable_declaration"}:
                        handle_statement(ch, is_exported=True)
        elif st == "function_declaration":
            n = stmt.child_by_field_name("name")
            if n is not None:
                handle_function_node(stmt, _text(n, src), None, is_exported, kind="function")
        elif st == "class_declaration":
            handle_class(stmt, is_exported)
        elif st == "interface_declaration":
            n = stmt.child_by_field_name("name")
            if n is not None:
                iname = _text(n, src)
                s_line = stmt.start_point.row + 1 + line_offset
                e_line = stmt.end_point.row + 1 + line_offset
                parsed.symbols.append(
                    RawSymbol(
                        kind="interface",
                        name=iname,
                        qualified_name=f"{mod_prefix}.{iname}",
                        start_line=s_line,
                        end_line=e_line,
                        signature=f"interface {iname}",
                        docstring=_extract_leading_comment(full_lines, s_line),
                        is_test=parsed.is_test,
                        is_exported=is_exported,
                    )
                )
        elif st in {"lexical_declaration", "variable_declaration"}:
            handle_variable_decl(stmt, is_exported)
        elif st == "expression_statement":
            _walk_calls(stmt, src, mod_prefix, line_offset, parsed.calls, parsed.url_references)

    for child in root.children:
        handle_statement(child, is_exported=False)


def parse_ts_js(file_path: str, source_text: str) -> ParsedFile:
    lower = file_path.lower()
    if lower.endswith(".tsx"):
        lang_key = "tsx"
        language = "typescript"
    elif lower.endswith(".ts"):
        lang_key = "typescript"
        language = "typescript"
    else:
        lang_key = "javascript"
        language = "javascript"

    lines = source_text.splitlines()
    parsed = ParsedFile(
        file_path=file_path,
        language=language,
        loc=len(lines),
        package_name=_module_prefix(file_path),
        is_test=is_test_file(file_path),
    )
    _parse_script_chunk(parsed, source_text, lang_key, 0, lines)
    return parsed


def _mask_html_comments_preserving_newlines(text: str) -> str:
    def _repl(match: re.Match[str]) -> str:
        return re.sub(r"[^\n]", " ", match.group(0))

    return HTML_COMMENT_RE.sub(_repl, text)


def parse_vue_sfc(file_path: str, source_text: str) -> ParsedFile:
    lines = source_text.splitlines()
    parsed = ParsedFile(
        file_path=file_path,
        language="vue",
        loc=len(lines),
        package_name=_module_prefix(file_path),
        is_test=is_test_file(file_path),
    )

    masked = _mask_html_comments_preserving_newlines(source_text)

    # Extract Vue <template> UI event bindings (@click="handler", @submit="onSave")
    ui_handlers: dict[str, list[str]] = {}
    tmpl_m = TEMPLATE_TAG_RE.search(masked)
    if tmpl_m:
        for ev_m in VUE_EVENT_RE.finditer(tmpl_m.group(1)):
            ev_name = f"@{ev_m.group(1)}"
            handler = ev_m.group(2)
            ui_handlers.setdefault(handler, [])
            if ev_name not in ui_handlers[handler]:
                ui_handlers[handler].append(ev_name)

    script_blocks_found = 0
    script_line_offsets: list[int] = []

    for m in SCRIPT_TAG_RE.finditer(masked):
        open_tag = m.group(1)
        inner_start = m.start(2)
        inner_end = m.end(2)
        inner_text = source_text[inner_start:inner_end]
        line_offset = source_text[:inner_start].count("\n")
        script_line_offsets.append(line_offset)
        script_blocks_found += 1

        lang_match = re.search(r"""lang\s*=\s*['"]([^'"]+)['"]""", open_tag, flags=re.IGNORECASE)
        raw_lang = (lang_match.group(1).lower() if lang_match else "js").strip()
        if raw_lang == "tsx":
            ts_lang = "tsx"
        elif raw_lang in {"ts", "typescript"}:
            ts_lang = "typescript"
        else:
            ts_lang = "javascript"

        _parse_script_chunk(parsed, inner_text, ts_lang, line_offset, lines, ui_event_handlers=ui_handlers)

    parsed.metadata["script_blocks"] = script_blocks_found
    parsed.metadata["script_line_offsets"] = script_line_offsets
    if ui_handlers:
        parsed.metadata["ui_events"] = ui_handlers
    return parsed
