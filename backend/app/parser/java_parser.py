from __future__ import annotations

import re
from collections import Counter
from tree_sitter import Node

from app.parser.base import ParsedFile, RawCall, RawDataOp, RawImport, RawSymbol, get_ts_parser
from app.parser.data_layer_parser import extract_sql_table_ops
from app.parser.scanner import is_test_file

ROUTE_ANNOTATIONS: dict[str, str] = {
    "GetMapping": "GET",
    "PostMapping": "POST",
    "PutMapping": "PUT",
    "DeleteMapping": "DELETE",
    "PatchMapping": "PATCH",
    "RequestMapping": "ANY",
    "GET": "GET",
    "POST": "POST",
    "PUT": "PUT",
    "DELETE": "DELETE",
}

CONTROLLER_ANNOTATIONS = {"RestController", "Controller", "RequestMapping", "Path"}
RPC_ANNOTATIONS = {"DubboReference", "Reference", "FeignClient"}
SQL_ANNOTATIONS = {
    "Select": "READS",
    "Insert": "WRITES",
    "Update": "WRITES",
    "Delete": "WRITES",
    "Query": "READS",
}
REDIS_WRITE_METHODS = {
    "set", "setIfAbsent", "setIfPresent", "delete", "increment", "decrement",
    "put", "putAll", "add", "remove", "expire", "execute",
    "tryPreDeduct", "rollbackPreDeduct", "preDeduct", "unlock", "tryLock", "acquireLock", "releaseLock",
}
REDIS_READ_METHODS = {"get", "hasKey", "opsForValue", "opsForHash", "opsForSet", "opsForZSet", "members", "range"}
REDIS_KEY_LIT_RE = re.compile(r"""["']([a-zA-Z][a-zA-Z0-9_:-]{2,40}:)[a-zA-Z0-9_:{}-]*["']""")


def _get_java_parser():
    return get_ts_parser("java")


def _text(node: Node | None, src: bytes) -> str:
    if node is None:
        return ""
    return src[node.start_byte : node.end_byte].decode("utf-8", errors="ignore")


def _clean_type_name(raw_type: str) -> str:
    cleaned = re.sub(r"@\w+(?:\([^)]*\))?\s*", "", raw_type).strip()
    cleaned = re.sub(r"<.*>", "", cleaned).strip()
    cleaned = cleaned.replace("[]", "").replace("...", "").strip()
    if "." in cleaned:
        cleaned = cleaned.split(".")[-1]
    return cleaned


def _extract_route_from_annotation(ann_text: str) -> tuple[str | None, str | None]:
    m = re.match(r"@(\w+)(?:\((.*)\))?", ann_text.strip(), flags=re.S)
    if not m:
        return None, None
    ann_name = m.group(1)
    if ann_name not in ROUTE_ANNOTATIONS:
        return None, None
    http_method = ROUTE_ANNOTATIONS[ann_name]
    args = (m.group(2) or "").strip()
    if ann_name == "RequestMapping":
        mm = re.search(r"RequestMethod\.(\w+)", args)
        if mm:
            http_method = mm.group(1)
    sm = re.search(r'"([^"]+)"', args)
    path = sm.group(1) if sm else ""
    return http_method, path


def _join_routes(base_route: str, sub_route: str) -> str:
    parts = []
    for p in (base_route, sub_route):
        s = (p or "").strip().strip("/")
        if s:
            parts.append(s)
    return "/" + "/".join(parts) if parts else "/"


def _collect_annotations(node: Node, src: bytes) -> list[str]:
    anns: list[str] = []
    for child in node.children:
        if child.type == "modifiers":
            for mod in child.children:
                if mod.type in {"marker_annotation", "annotation"}:
                    anns.append(_text(mod, src))
    return anns


def _extract_leading_comment(lines: list[str], start_line: int) -> str:
    idx = start_line - 2
    collected: list[str] = []
    in_block = False
    while idx >= 0 and len(collected) < 6:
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


def _parse_params(params_node: Node | None, src: bytes) -> tuple[int, dict[str, str], list[str]]:
    if params_node is None:
        return 0, {}, []
    count = 0
    param_types: dict[str, str] = {}
    ordered_types: list[str] = []
    for child in params_node.children:
        if child.type in {"formal_parameter", "spread_parameter"}:
            count += 1
            t_node = child.child_by_field_name("type")
            n_node = child.child_by_field_name("name")
            if n_node is None:
                for sub in child.children:
                    if sub.type == "variable_declarator":
                        n_node = sub.child_by_field_name("name")
                        break
            t_clean = _clean_type_name(_text(t_node, src)) if t_node is not None else "Object"
            ordered_types.append(t_clean)
            if n_node is not None and t_clean:
                param_types[_text(n_node, src)] = t_clean
    return count, param_types, ordered_types


def _extract_field_types(body_node: Node | None, src: bytes) -> tuple[dict[str, str], set[str]]:
    fields: dict[str, str] = {}
    rpc_fields: set[str] = set()
    if body_node is None:
        return fields, rpc_fields
    for child in body_node.children:
        if child.type == "field_declaration":
            t_node = child.child_by_field_name("type")
            if t_node is None:
                continue
            t_name = _clean_type_name(_text(t_node, src))
            f_anns = _collect_annotations(child, src)
            f_ann_names = {re.match(r"@(\w+)", a.strip()).group(1) for a in f_anns if re.match(r"@(\w+)", a.strip())}
            is_rpc = bool(f_ann_names & RPC_ANNOTATIONS)
            for sub in child.children:
                if sub.type == "variable_declarator":
                    n_node = sub.child_by_field_name("name")
                    if n_node is not None:
                        fname = _text(n_node, src)
                        fields[fname] = t_name
                        if is_rpc:
                            rpc_fields.add(fname)
    return fields, rpc_fields


def _extract_table_name_from_annotations(anns: list[str]) -> str | None:
    for a in anns:
        m = re.match(r"@(?:Table|TableName)\s*\((.*)\)", a.strip(), flags=re.S)
        if m:
            args = m.group(1)
            nm = re.search(r'(?:name|value)\s*=\s*"([^"]+)"', args) or re.search(r'"([^"]+)"', args)
            if nm:
                return nm.group(1).strip().lower()
    return None


def _walk_body_calls(
    node: Node,
    src: bytes,
    file_path: str,
    caller_qualified: str,
    scope_types: dict[str, str],
    rpc_fields: set[str],
    calls: list[RawCall],
    data_ops: list[RawDataOp],
) -> None:
    seen_data_ops: set[tuple[str, str, str]] = set()
    stack = [node]
    while stack:
        cur = stack.pop()
        ctype = cur.type
        if ctype == "local_variable_declaration":
            t_node = cur.child_by_field_name("type")
            t_name = _clean_type_name(_text(t_node, src)) if t_node is not None else ""
            if t_name and t_name != "var":
                for sub in cur.children:
                    if sub.type == "variable_declarator":
                        n_node = sub.child_by_field_name("name")
                        if n_node is not None:
                            scope_types[_text(n_node, src)] = t_name
            else:
                for sub in cur.children:
                    if sub.type == "variable_declarator":
                        n_node = sub.child_by_field_name("name")
                        v_node = sub.child_by_field_name("value")
                        if n_node is not None and v_node is not None and v_node.type == "object_creation_expression":
                            ct = v_node.child_by_field_name("type")
                            if ct is not None:
                                scope_types[_text(n_node, src)] = _clean_type_name(_text(ct, src))

        elif ctype == "method_invocation":
            name_node = cur.child_by_field_name("name")
            obj_node = cur.child_by_field_name("object")
            args_node = cur.child_by_field_name("arguments")
            if name_node is not None:
                callee_name = _text(name_node, src)
                receiver = _text(obj_node, src) if obj_node is not None else None
                receiver_type: str | None = None
                is_rpc = False
                line_no = cur.start_point.row + 1

                if receiver:
                    clean_recv = receiver.removeprefix("this.")
                    if clean_recv in rpc_fields:
                        is_rpc = True
                    if clean_recv in scope_types:
                        receiver_type = scope_types[clean_recv]
                    elif "." not in clean_recv and clean_recv and clean_recv[0].isupper():
                        receiver_type = clean_recv

                    # Detect Redis / Lua cache operations
                    recv_lower = (receiver_type or clean_recv).lower()
                    if any(tok in recv_lower for tok in ("redis", "jedis", "redisson", "lua")) or callee_name in {
                        "tryPreDeduct",
                        "rollbackPreDeduct",
                    }:
                        args_txt = _text(args_node, src) if args_node is not None else ""
                        key_m = REDIS_KEY_LIT_RE.search(args_txt)
                        if key_m:
                            cache_name = f"redis:{key_m.group(1).rstrip(':')}"
                        elif "lua" in recv_lower or "deduct" in callee_name.lower():
                            cache_name = f"redis:lua:{callee_name}"
                        else:
                            cache_name = "redis:cache"
                        op_kind = "WRITES" if callee_name in REDIS_WRITE_METHODS else "READS"
                        dkey = ("cache", cache_name, op_kind)
                        if dkey not in seen_data_ops:
                            seen_data_ops.add(dkey)
                            data_ops.append(
                                RawDataOp(
                                    caller_qualified=caller_qualified,
                                    target_kind="cache",
                                    target_name=cache_name,
                                    op=op_kind,
                                    line=line_no,
                                    evidence_file=file_path,
                                )
                            )

                # Detect inline SQL inside JdbcTemplate / query calls
                if args_node is not None and callee_name.lower() in {
                    "query", "queryforlist", "queryforobject", "queryformap", "update", "execute", "batchupdate", "createnativequery"
                }:
                    args_txt = _text(args_node, src)
                    if any(k in args_txt.upper() for k in ("SELECT ", "INSERT ", "UPDATE ", "DELETE ")):
                        for tbl, op_kind in extract_sql_table_ops(args_txt):
                            dkey = ("table", tbl, op_kind)
                            if dkey not in seen_data_ops:
                                seen_data_ops.add(dkey)
                                data_ops.append(
                                    RawDataOp(
                                        caller_qualified=caller_qualified,
                                        target_kind="table",
                                        target_name=tbl,
                                        op=op_kind,
                                        line=line_no,
                                        evidence_file=file_path,
                                    )
                                )

                arg_count = sum(1 for c in args_node.named_children) if args_node is not None else 0
                calls.append(
                    RawCall(
                        caller_qualified=caller_qualified,
                        callee_name=callee_name,
                        receiver=receiver,
                        receiver_type=receiver_type,
                        line=line_no,
                        arg_count=arg_count,
                        is_rpc=is_rpc,
                    )
                )

        elif ctype == "object_creation_expression":
            type_node = cur.child_by_field_name("type")
            if type_node is not None:
                t_name = _clean_type_name(_text(type_node, src))
                if t_name:
                    calls.append(
                        RawCall(
                            caller_qualified=caller_qualified,
                            callee_name=t_name,
                            receiver=None,
                            receiver_type=t_name,
                            line=cur.start_point.row + 1,
                            arg_count=0,
                        )
                    )

        for child in reversed(cur.children):
            stack.append(child)


def _format_param_sig(param_types: list[str]) -> str:
    if not param_types:
        return "()"
    if len(param_types) <= 3:
        return f"({', '.join(param_types)})"
    return f"({', '.join(param_types[:2])}, +{len(param_types) - 2})"


def parse_java(file_path: str, source_text: str) -> ParsedFile:
    src = source_text.encode("utf-8", errors="ignore")
    lines = source_text.splitlines()
    parser = _get_java_parser()
    tree = parser.parse(src)
    root = tree.root_node

    parsed = ParsedFile(
        file_path=file_path,
        language="java",
        loc=len(lines),
        is_test=is_test_file(file_path),
    )

    package_name: str | None = None
    for child in root.children:
        if child.type == "package_declaration":
            raw_pkg = _text(child, src).strip().removeprefix("package").rstrip(";").strip()
            package_name = raw_pkg
            parsed.package_name = package_name
        elif child.type == "import_declaration":
            raw_imp = _text(child, src).strip().removeprefix("import").rstrip(";").strip()
            if raw_imp.startswith("static "):
                raw_imp = raw_imp.removeprefix("static ").strip()
            if raw_imp.endswith(".*"):
                parsed.imports.append(
                    RawImport(module=raw_imp[:-2], imported_name="*", line=child.start_point.row + 1, is_wildcard=True)
                )
            else:
                parts = raw_imp.rsplit(".", 1)
                if len(parts) == 2:
                    parsed.imports.append(
                        RawImport(module=parts[0], imported_name=parts[1], line=child.start_point.row + 1)
                    )
                else:
                    parsed.imports.append(RawImport(module=raw_imp, line=child.start_point.row + 1))

    def process_type_decl(type_node: Node, enclosing_qname: str | None) -> None:
        name_node = type_node.child_by_field_name("name")
        if name_node is None:
            return
        type_name = _text(name_node, src)
        prefix = enclosing_qname or package_name or file_path
        qname = f"{prefix}.{type_name}" if prefix else type_name

        kind_map = {
            "class_declaration": "class",
            "interface_declaration": "interface",
            "enum_declaration": "enum",
            "record_declaration": "class",
        }
        kind = kind_map.get(type_node.type, "class")
        anns = _collect_annotations(type_node, src)
        ann_names = {re.match(r"@(\w+)", a.strip()).group(1) for a in anns if re.match(r"@(\w+)", a.strip())}
        is_controller = bool(ann_names & CONTROLLER_ANNOTATIONS)

        class_base_route = ""
        for a in anns:
            _, r = _extract_route_from_annotation(a)
            if r is not None:
                class_base_route = r
                break

        entity_table = _extract_table_name_from_annotations(anns)
        start_line = type_node.start_point.row + 1
        end_line = type_node.end_point.row + 1
        if entity_table:
            parsed.data_ops.append(
                RawDataOp(
                    caller_qualified=qname,
                    target_kind="table",
                    target_name=entity_table,
                    op="READS",
                    line=start_line,
                    evidence_file=file_path,
                )
            )

        bases: list[str] = []
        interfaces: list[str] = []
        superclass = type_node.child_by_field_name("superclass")
        if superclass is not None:
            for sub in superclass.named_children:
                bases.append(_clean_type_name(_text(sub, src)))
        super_ifaces = type_node.child_by_field_name("interfaces")
        if super_ifaces is not None:
            for sub in super_ifaces.named_children:
                if sub.type == "type_list":
                    for item in sub.named_children:
                        interfaces.append(_clean_type_name(_text(item, src)))
                else:
                    interfaces.append(_clean_type_name(_text(sub, src)))
        for child in type_node.children:
            if child.type == "extends_interfaces":
                for sub in child.named_children:
                    if sub.type == "type_list":
                        for item in sub.named_children:
                            bases.append(_clean_type_name(_text(item, src)))
                    else:
                        bases.append(_clean_type_name(_text(sub, src)))

        body_node = type_node.child_by_field_name("body")
        fields, rpc_fields = _extract_field_types(body_node, src)

        parsed.symbols.append(
            RawSymbol(
                kind=kind,
                name=type_name,
                qualified_name=qname,
                start_line=start_line,
                end_line=end_line,
                parent_qualified=enclosing_qname,
                signature=f"{kind} {type_name}",
                annotations=anns,
                route=class_base_route or None,
                bases=[b for b in bases if b],
                interfaces=[i for i in interfaces if i],
                fields=fields,
                rpc_fields=rpc_fields,
                docstring=_extract_leading_comment(lines, start_line),
                is_test=parsed.is_test or type_name.endswith("Test") or type_name.endswith("Tests"),
                is_exported=True,
                is_transactional="Transactional" in ann_names,
            )
        )

        if body_node is None:
            return

        ctor_param_types: dict[str, str] = {}
        method_nodes: list[Node] = []
        method_name_counts: Counter[str] = Counter()

        for child in body_node.children:
            if child.type in {"method_declaration", "constructor_declaration"}:
                mn = child.child_by_field_name("name")
                if mn is not None:
                    method_nodes.append(child)
                    method_name_counts[_text(mn, src)] += 1
                if child.type == "constructor_declaration":
                    _, ptypes, _ = _parse_params(child.child_by_field_name("parameters"), src)
                    ctor_param_types.update(ptypes)

        combined_class_fields = {**ctor_param_types, **fields}
        combined_class_fields["this"] = type_name

        for child in method_nodes:
            m_name_node = child.child_by_field_name("name")
            if m_name_node is None:
                continue
            raw_m_name = _text(m_name_node, src)
            m_anns = _collect_annotations(child, src)
            m_ann_names = {re.match(r"@(\w+)", a.strip()).group(1) for a in m_anns if re.match(r"@(\w+)", a.strip())}
            param_count, param_types, ordered_types = _parse_params(child.child_by_field_name("parameters"), src)

            # Overload disambiguation: distinct display name + qualified_name when overloaded in same class
            is_overloaded = method_name_counts[raw_m_name] > 1
            param_sig = _format_param_sig(ordered_types)
            display_name = f"{raw_m_name}{param_sig}" if is_overloaded else raw_m_name
            m_qname = f"{qname}.{raw_m_name}{param_sig}" if is_overloaded else f"{qname}.{raw_m_name}"

            http_method: str | None = None
            method_route: str | None = None
            for a in m_anns:
                hm, r = _extract_route_from_annotation(a)
                if hm is not None:
                    http_method = hm
                    method_route = _join_routes(class_base_route, r or "")
                    break

            m_kind = "endpoint" if (method_route is not None or (is_controller and http_method is not None)) else "method"
            m_start = child.start_point.row + 1
            m_end = child.end_point.row + 1
            ret_node = child.child_by_field_name("type")
            ret_str = _text(ret_node, src).strip() if ret_node is not None else ""
            sig_prefix = f"{ret_str} " if ret_str else ""
            signature = f"{sig_prefix}{raw_m_name}{param_sig}"

            # Extract MyBatis / Spring Data SQL annotations (@Select, @Insert, @Update, @Delete, @Query)
            for a in m_anns:
                am = re.match(r"@(\w+)\s*\((.*)\)", a.strip(), flags=re.S)
                if am and am.group(1) in SQL_ANNOTATIONS:
                    def_op = SQL_ANNOTATIONS[am.group(1)]
                    for tbl, op_kind in extract_sql_table_ops(am.group(2), default_op=def_op):
                        parsed.data_ops.append(
                            RawDataOp(
                                caller_qualified=m_qname,
                                target_kind="table",
                                target_name=tbl,
                                op=op_kind,
                                line=m_start,
                                evidence_file=file_path,
                            )
                        )

            m_is_test = parsed.is_test or "Test" in m_ann_names or "ParameterizedTest" in m_ann_names
            parsed.symbols.append(
                RawSymbol(
                    kind=m_kind,
                    name=display_name,
                    qualified_name=m_qname,
                    start_line=m_start,
                    end_line=m_end,
                    parent_qualified=qname,
                    signature=signature,
                    param_count=param_count,
                    param_types=ordered_types,
                    annotations=m_anns,
                    route=method_route,
                    http_method=http_method,
                    docstring=_extract_leading_comment(lines, m_start),
                    is_test=m_is_test,
                    is_exported=True,
                    is_transactional="Transactional" in m_ann_names,
                )
            )

            m_body = child.child_by_field_name("body")
            if m_body is not None:
                scope_types = {**combined_class_fields, **param_types}
                _walk_body_calls(m_body, src, file_path, m_qname, scope_types, rpc_fields, parsed.calls, parsed.data_ops)

        for child in body_node.children:
            if child.type in {"class_declaration", "interface_declaration", "enum_declaration", "record_declaration"}:
                process_type_decl(child, qname)

    for child in root.children:
        if child.type in {"class_declaration", "interface_declaration", "enum_declaration", "record_declaration"}:
            process_type_decl(child, None)

    return parsed
