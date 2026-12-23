from __future__ import annotations

import re
from tree_sitter import Node

from app.parser.base import ParsedFile, RawCall, RawDataOp, RawImport, RawSymbol, RawUrlRef, get_ts_parser
from app.parser.data_layer_parser import extract_sql_table_ops
from app.parser.scanner import is_test_file

HTTP_DECORATOR_METHODS = {"get", "post", "put", "delete", "patch", "options", "head", "route", "api_route"}
HTTP_CALL_METHODS = {"get", "post", "put", "delete", "patch"}
URL_LITERAL_RE = re.compile(r"""(?:https?://[^/\s'"]+)?(/[a-zA-Z0-9_\-./{}]+)""")
TABLENAME_RE = re.compile(r"""__tablename__\s*=\s*['"]([a-zA-Z_][a-zA-Z0-9_]*)['"]""")


def _get_python_parser():
    return get_ts_parser("python")


def _text(node: Node | None, src: bytes) -> str:
    if node is None:
        return ""
    return src[node.start_byte : node.end_byte].decode("utf-8", errors="ignore")


def _module_name_from_path(file_path: str) -> str:
    p = file_path.replace("\\", "/")
    if p.endswith("/__init__.py"):
        p = p[: -len("/__init__.py")]
    elif p.endswith(".py"):
        p = p[:-3]
    return p.replace("/", ".")


def _extract_docstring(body_node: Node | None, src: bytes) -> str:
    if body_node is None:
        return ""
    for child in body_node.named_children:
        if child.type == "expression_statement":
            first = child.named_children[0] if child.named_children else None
            if first is not None and first.type == "string":
                raw = _text(first, src).strip()
                raw = re.sub(r'^[rRuUfFbB]{0,2}("""|\'\'\'|"|\')', "", raw)
                raw = re.sub(r'("""|\'\'\'|"|\')$', "", raw)
                return " ".join(raw.split())[:240]
        break
    return ""


def _parse_decorator_route(dec_text: str) -> tuple[str | None, str | None]:
    m = re.match(r"@[\w.]+\.(\w+)\((.*)\)", dec_text.strip(), flags=re.S)
    if not m:
        return None, None
    method_tok = m.group(1).lower()
    if method_tok not in HTTP_DECORATOR_METHODS:
        return None, None
    args = m.group(2)
    sm = re.search(r"""['"]([^'"]+)['"]""", args)
    route = sm.group(1) if sm else "/"
    http_method = "ANY" if method_tok in {"route", "api_route"} else method_tok.upper()
    if method_tok == "route":
        mm = re.search(r"""methods\s*=\s*\[['"](\w+)['"]""", args)
        if mm:
            http_method = mm.group(1).upper()
    return http_method, route


def _parse_params(params_node: Node | None, src: bytes) -> tuple[int, dict[str, str], list[str]]:
    if params_node is None:
        return 0, {}, []
    count = 0
    param_types: dict[str, str] = {}
    ordered_types: list[str] = []
    for child in params_node.named_children:
        ctype = child.type
        if ctype == "identifier":
            name = _text(child, src)
            if name not in {"self", "cls"}:
                count += 1
                ordered_types.append(name)
        elif ctype in {"typed_parameter", "typed_default_parameter"}:
            name = ""
            type_name = ""
            for sub in child.named_children:
                if sub.type == "identifier" and not name:
                    name = _text(sub, src)
                elif sub.type == "type":
                    type_name = _text(sub, src).strip().split("[")[0].split(".")[-1]
            if name and name not in {"self", "cls"}:
                count += 1
                ordered_types.append(type_name or name)
            if name and type_name:
                param_types[name] = type_name
        elif ctype in {"default_parameter", "list_splat_pattern", "dictionary_splat_pattern"}:
            count += 1
    return count, param_types, ordered_types


def _walk_calls(
    body_node: Node,
    src: bytes,
    file_path: str,
    caller_qualified: str,
    scope_types: dict[str, str],
    calls: list[RawCall],
    url_refs: list[RawUrlRef],
    data_ops: list[RawDataOp],
) -> None:
    stack = [body_node]
    while stack:
        cur = stack.pop()
        ctype = cur.type
        if ctype in {"function_definition", "class_definition"} and cur is not body_node:
            continue

        if ctype == "assignment":
            left = cur.child_by_field_name("left")
            right = cur.child_by_field_name("right")
            type_node = cur.child_by_field_name("type")
            if left is not None:
                lname = _text(left, src).strip()
                if type_node is not None:
                    scope_types[lname] = _text(type_node, src).strip().split("[")[0].split(".")[-1]
                elif right is not None and right.type == "call":
                    fn = right.child_by_field_name("function")
                    if fn is not None:
                        fn_text = _text(fn, src).strip().split(".")[-1]
                        if fn_text and fn_text[0].isupper():
                            scope_types[lname] = fn_text

        elif ctype == "call":
            fn = cur.child_by_field_name("function")
            args = cur.child_by_field_name("arguments")
            if fn is not None:
                arg_count = sum(1 for c in args.named_children) if args is not None else 0
                line = cur.start_point.row + 1
                callee = ""
                receiver: str | None = None
                if fn.type == "attribute":
                    obj = fn.child_by_field_name("object")
                    attr = fn.child_by_field_name("attribute")
                    receiver = _text(obj, src) if obj is not None else None
                    callee = _text(attr, src) if attr is not None else ""
                    recv_type = scope_types.get(receiver or "")
                    if not recv_type and receiver and receiver[0].isupper() and "." not in receiver:
                        recv_type = receiver
                    if callee:
                        calls.append(
                            RawCall(
                                caller_qualified=caller_qualified,
                                callee_name=callee,
                                receiver=receiver,
                                receiver_type=recv_type,
                                line=line,
                                arg_count=arg_count,
                            )
                        )
                    if receiver and "redis" in receiver.lower():
                        op_kind = "WRITES" if callee in {"set", "setex", "setnx", "hset", "incr", "decr", "delete", "eval", "evalsha"} else "READS"
                        data_ops.append(
                            RawDataOp(
                                caller_qualified=caller_qualified,
                                target_kind="cache",
                                target_name="redis:cache",
                                op=op_kind,
                                line=line,
                                evidence_file=file_path,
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
                    args_text = _text(args, src)
                    http_m = callee.upper() if callee.lower() in HTTP_CALL_METHODS else "ANY"
                    for m in re.finditer(r"""['"]([^'"]{2,160})['"]""", args_text):
                        lit = m.group(1)
                        if "/" in lit and not lit.startswith("//") and ("api" in lit or lit.startswith("/") or "http" in lit):
                            um = URL_LITERAL_RE.search(lit)
                            if um:
                                candidate = um.group(1).split("?")[0]
                                if len(candidate) >= 3 and candidate.count("/") >= 1:
                                    url_refs.append(
                                        RawUrlRef(
                                            caller_qualified=caller_qualified,
                                            url_path=candidate,
                                            http_method=http_m,
                                            line=line,
                                        )
                                    )
                    if callee in {"execute", "executemany", "executescript"}:
                        if any(k in args_text.upper() for k in ("SELECT ", "INSERT ", "UPDATE ", "DELETE ")):
                            for tbl, op_kind in extract_sql_table_ops(args_text):
                                data_ops.append(
                                    RawDataOp(
                                        caller_qualified=caller_qualified,
                                        target_kind="table",
                                        target_name=tbl,
                                        op=op_kind,
                                        line=line,
                                        evidence_file=file_path,
                                    )
                                )

        for child in reversed(cur.children):
            stack.append(child)


def parse_python(file_path: str, source_text: str) -> ParsedFile:
    src = source_text.encode("utf-8", errors="ignore")
    lines = source_text.splitlines()
    parser = _get_python_parser()
    tree = parser.parse(src)
    root = tree.root_node

    mod_qname = _module_name_from_path(file_path)
    parsed = ParsedFile(
        file_path=file_path,
        language="python",
        loc=len(lines),
        package_name=mod_qname,
        is_test=is_test_file(file_path),
    )

    module_scope_types: dict[str, str] = {}
    router_prefix = ""
    prefix_match = re.search(r"""APIRouter\([^)]*prefix\s*=\s*['"]([^'"]+)['"]""", source_text)
    if prefix_match:
        router_prefix = prefix_match.group(1).rstrip("/")

    def handle_import(node: Node) -> None:
        line = node.start_point.row + 1
        if node.type == "import_statement":
            for child in node.named_children:
                if child.type == "dotted_name":
                    mod = _text(child, src)
                    parsed.imports.append(RawImport(module=mod, alias=mod.split(".")[0], line=line))
                elif child.type == "aliased_import":
                    name_n = child.child_by_field_name("name")
                    alias_n = child.child_by_field_name("alias")
                    if name_n is not None:
                        parsed.imports.append(
                            RawImport(
                                module=_text(name_n, src),
                                alias=_text(alias_n, src) if alias_n is not None else None,
                                line=line,
                            )
                        )
        elif node.type == "import_from_statement":
            mod_node = node.child_by_field_name("module_name")
            mod_name = _text(mod_node, src) if mod_node is not None else ""
            is_rel = mod_name.startswith(".")
            saw_names = False
            for child in node.named_children:
                if child is mod_node:
                    continue
                if child.type == "dotted_name":
                    saw_names = True
                    imp = _text(child, src)
                    parsed.imports.append(RawImport(module=mod_name, imported_name=imp, line=line, is_relative=is_rel))
                elif child.type == "aliased_import":
                    saw_names = True
                    n = child.child_by_field_name("name")
                    a = child.child_by_field_name("alias")
                    parsed.imports.append(
                        RawImport(
                            module=mod_name,
                            imported_name=_text(n, src) if n is not None else None,
                            alias=_text(a, src) if a is not None else None,
                            line=line,
                            is_relative=is_rel,
                        )
                    )
                elif child.type == "wildcard_import":
                    saw_names = True
                    parsed.imports.append(
                        RawImport(module=mod_name, imported_name="*", line=line, is_wildcard=True, is_relative=is_rel)
                    )
            if not saw_names and mod_name:
                parsed.imports.append(RawImport(module=mod_name, line=line, is_relative=is_rel))

    def handle_function(fn_node: Node, parent_qname: str | None, decorators: list[str], class_fields: dict[str, str]) -> None:
        name_node = fn_node.child_by_field_name("name")
        if name_node is None:
            return
        fn_name = _text(name_node, src)
        qname = f"{parent_qname}.{fn_name}" if parent_qname else f"{mod_qname}.{fn_name}"
        param_count, param_types, ordered_types = _parse_params(fn_node.child_by_field_name("parameters"), src)
        body = fn_node.child_by_field_name("body")

        http_method: str | None = None
        route: str | None = None
        for d in decorators:
            hm, r = _parse_decorator_route(d)
            if hm is not None:
                http_method = hm
                full_r = f"{router_prefix}/{r.lstrip('/')}" if router_prefix else (r or "/")
                route = "/" + full_r.lstrip("/")
                break

        kind = "endpoint" if route is not None else ("method" if parent_qname else "function")
        fn_is_test = parsed.is_test or fn_name.startswith("test_")
        start_line = fn_node.start_point.row + 1
        end_line = fn_node.end_point.row + 1

        parsed.symbols.append(
            RawSymbol(
                kind=kind,
                name=fn_name,
                qualified_name=qname,
                start_line=start_line,
                end_line=end_line,
                parent_qualified=parent_qname,
                signature=f"def {fn_name}({', '.join(ordered_types[:3])})",
                param_count=param_count,
                param_types=ordered_types,
                annotations=decorators,
                route=route,
                http_method=http_method,
                docstring=_extract_docstring(body, src),
                is_test=fn_is_test,
                is_exported=not fn_name.startswith("_"),
            )
        )

        if body is not None:
            scope_types = {**module_scope_types, **class_fields, **param_types}
            _walk_calls(body, src, file_path, qname, scope_types, parsed.calls, parsed.url_references, parsed.data_ops)

    def handle_class(cls_node: Node, decorators: list[str]) -> None:
        name_node = cls_node.child_by_field_name("name")
        if name_node is None:
            return
        cls_name = _text(name_node, src)
        qname = f"{mod_qname}.{cls_name}"
        bases: list[str] = []
        sup = cls_node.child_by_field_name("superclasses")
        if sup is not None:
            for item in sup.named_children:
                b = _text(item, src).strip().split("[")[0].split(".")[-1]
                if b and b != "object":
                    bases.append(b)
        body = cls_node.child_by_field_name("body")
        start_line = cls_node.start_point.row + 1
        end_line = cls_node.end_point.row + 1

        if body is not None:
            tm = TABLENAME_RE.search(_text(body, src))
            if tm:
                parsed.data_ops.append(
                    RawDataOp(
                        caller_qualified=qname,
                        target_kind="table",
                        target_name=tm.group(1).lower(),
                        op="READS",
                        line=start_line,
                        evidence_file=file_path,
                    )
                )

        parsed.symbols.append(
            RawSymbol(
                kind="class",
                name=cls_name,
                qualified_name=qname,
                start_line=start_line,
                end_line=end_line,
                parent_qualified=None,
                signature=f"class {cls_name}",
                annotations=decorators,
                bases=bases,
                docstring=_extract_docstring(body, src),
                is_test=parsed.is_test or cls_name.startswith("Test"),
                is_exported=not cls_name.startswith("_"),
            )
        )

        if body is None:
            return

        class_fields: dict[str, str] = {"self": cls_name, "cls": cls_name}
        for child in body.children:
            if child.type == "decorated_definition":
                decs = [_text(c, src) for c in child.children if c.type == "decorator"]
                defn = child.child_by_field_name("definition")
                if defn is not None and defn.type == "function_definition":
                    handle_function(defn, qname, decs, class_fields)
            elif child.type == "function_definition":
                handle_function(child, qname, [], class_fields)

    for child in root.children:
        if child.type in {"import_statement", "import_from_statement"}:
            handle_import(child)
        elif child.type == "decorated_definition":
            decs = [_text(c, src) for c in child.children if c.type == "decorator"]
            defn = child.child_by_field_name("definition")
            if defn is not None:
                if defn.type == "function_definition":
                    handle_function(defn, None, decs, {})
                elif defn.type == "class_definition":
                    handle_class(defn, decs)
        elif child.type == "function_definition":
            handle_function(child, None, [], {})
        elif child.type == "class_definition":
            handle_class(child, [])
        elif child.type == "expression_statement":
            first = child.named_children[0] if child.named_children else None
            if first is not None and first.type == "assignment":
                left = first.child_by_field_name("left")
                right = first.child_by_field_name("right")
                if left is not None and right is not None and right.type == "call":
                    fn = right.child_by_field_name("function")
                    if fn is not None:
                        fn_name = _text(fn, src).strip().split(".")[-1]
                        if fn_name and fn_name[0].isupper():
                            module_scope_types[_text(left, src).strip()] = fn_name
            _walk_calls(child, src, file_path, mod_qname, module_scope_types, parsed.calls, parsed.url_references, parsed.data_ops)

    return parsed
