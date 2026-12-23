from __future__ import annotations

import re
from app.parser.base import ParsedFile, RawDataOp

SQL_STOPWORDS: frozenset[str] = frozenset(
    {
        "select", "from", "where", "and", "or", "set", "values", "into", "update", "delete",
        "insert", "inner", "left", "right", "outer", "join", "on", "as", "by", "group", "order",
        "limit", "offset", "having", "union", "all", "distinct", "case", "when", "then", "else",
        "end", "null", "not", "in", "is", "like", "between", "exists", "dual", "if", "test",
    }
)

MAPPER_NS_RE = re.compile(r'<mapper\b[^>]*namespace\s*=\s*["\']([^"\']+)["\']', flags=re.IGNORECASE)
STATEMENT_RE = re.compile(
    r"<(select|insert|update|delete)\b[^>]*\bid\s*=\s*[\"']([^\"']+)[\"'][^>]*>(.*?)</\1>",
    flags=re.IGNORECASE | re.DOTALL,
)
XML_COMMENT_RE = re.compile(r"<!--.*?-->", flags=re.DOTALL)
XML_TAG_RE = re.compile(r"<[^>]+>")

SQL_READ_RE = re.compile(
    r"\b(?:from|join)\s+[`\"'\[]?([a-zA-Z_][a-zA-Z0-9_.]*)[`\"'\]]?",
    flags=re.IGNORECASE,
)
SQL_WRITE_INSERT_RE = re.compile(
    r"\binsert\s+(?:ignore\s+)?(?:into\s+)?[`\"'\[]?([a-zA-Z_][a-zA-Z0-9_.]*)[`\"'\]]?",
    flags=re.IGNORECASE,
)
SQL_WRITE_UPDATE_RE = re.compile(
    r"\bupdate\s+[`\"'\[]?([a-zA-Z_][a-zA-Z0-9_.]*)[`\"'\]]?",
    flags=re.IGNORECASE,
)
SQL_WRITE_DELETE_RE = re.compile(
    r"\bdelete\s+from\s+[`\"'\[]?([a-zA-Z_][a-zA-Z0-9_.]*)[`\"'\]]?",
    flags=re.IGNORECASE,
)

REDIS_LUA_CMD_RE = re.compile(
    r"""redis\.call\s*\(\s*['"](GET|SET|SETNX|SETEX|INCR|DECR|INCRBY|DECRBY|DEL|HGET|HSET|HINCRBY|EXPIRE|ZADD|SADD|LPUSH|RPUSH)['"]""",
    flags=re.IGNORECASE,
)


def _clean_table_name(raw: str) -> str | None:
    name = raw.strip().strip("`\"'[]").split(".")[-1]
    if not name or len(name) < 2 or len(name) > 64:
        return None
    if name.lower() in SQL_STOPWORDS:
        return None
    if not re.match(r"^[a-zA-Z_][a-zA-Z0-9_]*$", name):
        return None
    return name.lower()


def extract_sql_table_ops(sql_text: str, default_op: str = "READS") -> list[tuple[str, str]]:
    """Extract (table_name, READS|WRITES) tuples from a SQL fragment."""
    cleaned = XML_TAG_RE.sub(" ", sql_text)
    ops: dict[tuple[str, str], None] = {}

    for m in SQL_WRITE_INSERT_RE.finditer(cleaned):
        tbl = _clean_table_name(m.group(1))
        if tbl:
            ops[(tbl, "WRITES")] = None
    for m in SQL_WRITE_UPDATE_RE.finditer(cleaned):
        tbl = _clean_table_name(m.group(1))
        if tbl:
            ops[(tbl, "WRITES")] = None
    for m in SQL_WRITE_DELETE_RE.finditer(cleaned):
        tbl = _clean_table_name(m.group(1))
        if tbl:
            ops[(tbl, "WRITES")] = None
    for m in SQL_READ_RE.finditer(cleaned):
        tbl = _clean_table_name(m.group(1))
        if tbl:
            op_kind = "WRITES" if default_op == "WRITES" and (tbl, "WRITES") in ops else "READS"
            if (tbl, "WRITES") not in ops:
                ops[(tbl, op_kind)] = None

    return list(ops.keys())


def parse_mybatis_xml(file_path: str, source_text: str) -> ParsedFile:
    lines = source_text.splitlines()
    parsed = ParsedFile(
        file_path=file_path,
        language="xml",
        loc=len(lines),
        is_test=False,
    )

    masked = XML_COMMENT_RE.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), source_text)
    ns_match = MAPPER_NS_RE.search(masked)
    if not ns_match:
        return parsed

    namespace = ns_match.group(1).strip()
    parsed.package_name = namespace

    for m in STATEMENT_RE.finditer(masked):
        tag = m.group(1).lower()
        stmt_id = m.group(2).strip()
        body = m.group(3)
        line_no = source_text[: m.start()].count("\n") + 1
        caller_q = f"{namespace}.{stmt_id}"
        default_op = "READS" if tag == "select" else "WRITES"
        for tbl, op_kind in extract_sql_table_ops(body, default_op=default_op):
            parsed.data_ops.append(
                RawDataOp(
                    caller_qualified=caller_q,
                    target_kind="table",
                    target_name=tbl,
                    op=op_kind,
                    line=line_no,
                    evidence_file=file_path,
                )
            )

    return parsed


def parse_lua_script(file_path: str, source_text: str) -> ParsedFile:
    lines = source_text.splitlines()
    parsed = ParsedFile(
        file_path=file_path,
        language="lua",
        loc=len(lines),
        is_test=False,
    )
    stem = file_path.rsplit("/", 1)[-1].removesuffix(".lua")
    writes = False
    reads = False
    for m in REDIS_LUA_CMD_RE.finditer(source_text):
        cmd = m.group(1).upper()
        if cmd in {"GET", "HGET"}:
            reads = True
        else:
            writes = True
    if reads or writes:
        parsed.data_ops.append(
            RawDataOp(
                caller_qualified=stem,
                target_kind="cache",
                target_name=f"redis:lua:{stem}",
                op="WRITES" if writes else "READS",
                line=1,
                evidence_file=file_path,
            )
        )
    return parsed
