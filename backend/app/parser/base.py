from __future__ import annotations

import hashlib
import threading
from dataclasses import dataclass, field
from typing import Any
from tree_sitter import Parser
from tree_sitter_language_pack import get_language

_PARSER_LOCAL = threading.local()


def get_ts_parser(language: str) -> Parser:
    """Thread-local cached tree-sitter Parser backed by tree_sitter_language_pack."""
    cache = getattr(_PARSER_LOCAL, "parsers", None)
    if cache is None:
        cache = {}
        _PARSER_LOCAL.parsers = cache
    parser = cache.get(language)
    if parser is None:
        lang = get_language(language)
        parser = Parser(lang)
        cache[language] = parser
    return parser


def make_stable_id(*parts: str) -> str:
    raw = "::".join(parts)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


@dataclass(slots=True)
class RawImport:
    module: str
    imported_name: str | None = None
    alias: str | None = None
    line: int = 1
    is_wildcard: bool = False
    is_relative: bool = False


@dataclass(slots=True)
class RawCall:
    caller_qualified: str
    callee_name: str
    receiver: str | None = None
    receiver_type: str | None = None
    line: int = 1
    arg_count: int = 0
    is_rpc: bool = False


@dataclass(slots=True)
class RawUrlRef:
    caller_qualified: str
    url_path: str
    http_method: str = "ANY"
    line: int = 1


@dataclass(slots=True)
class RawDataOp:
    caller_qualified: str
    target_kind: str  # "table" | "cache"
    target_name: str
    op: str  # "READS" | "WRITES"
    line: int = 1
    evidence_file: str | None = None


@dataclass(slots=True)
class RawSymbol:
    kind: str  # class | interface | enum | function | method | endpoint
    name: str
    qualified_name: str
    start_line: int
    end_line: int
    parent_qualified: str | None = None
    signature: str = ""
    param_count: int = 0
    param_types: list[str] = field(default_factory=list)
    annotations: list[str] = field(default_factory=list)
    route: str | None = None
    http_method: str | None = None
    bases: list[str] = field(default_factory=list)
    interfaces: list[str] = field(default_factory=list)
    fields: dict[str, str] = field(default_factory=dict)  # field_name -> declared_type
    rpc_fields: set[str] = field(default_factory=set)
    docstring: str = ""
    is_test: bool = False
    is_exported: bool = False
    is_transactional: bool = False
    ui_events: list[str] = field(default_factory=list)


@dataclass(slots=True)
class ParsedFile:
    file_path: str  # posix relative path
    language: str   # java | python | typescript | javascript | vue | xml | lua
    loc: int
    package_name: str | None = None
    is_test: bool = False
    imports: list[RawImport] = field(default_factory=list)
    symbols: list[RawSymbol] = field(default_factory=list)
    calls: list[RawCall] = field(default_factory=list)
    url_references: list[RawUrlRef] = field(default_factory=list)
    data_ops: list[RawDataOp] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
