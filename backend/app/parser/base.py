from __future__ import annotations

import ctypes
import hashlib
import json
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from tree_sitter import Language, Parser

_PARSER_LOCAL = threading.local()
_FROZEN_LANG_LOCK = threading.Lock()
_FROZEN_MANIFEST: dict[str, dict[str, str]] | None = None
_LOADED_LIBS: dict[str, ctypes.CDLL] = {}
_LOADED_LANGS: dict[str, Language] = {}


def _get_bundled_ts_cache_dir() -> Path | None:
    if not getattr(sys, "frozen", False):
        return None
    meipass = getattr(sys, "_MEIPASS", None)
    if not meipass:
        return None
    bundled = Path(meipass) / "ts_cache"
    return bundled if (bundled / "grammars.json").is_file() else None


def _load_frozen_language(bundled_cache: Path, language: str) -> Language:
    global _FROZEN_MANIFEST
    cached = _LOADED_LANGS.get(language)
    if cached is not None:
        return cached

    with _FROZEN_LANG_LOCK:
        cached = _LOADED_LANGS.get(language)
        if cached is not None:
            return cached

        if _FROZEN_MANIFEST is None:
            _FROZEN_MANIFEST = json.loads((bundled_cache / "grammars.json").read_text(encoding="utf-8"))

        entry = _FROZEN_MANIFEST.get(language)
        if entry is None:
            raise LookupError(f"Language '{language}' is not bundled in offline grammar cache")

        lib_file = entry["file"]
        symbol = entry["symbol"]
        lib = _LOADED_LIBS.get(lib_file)
        if lib is None:
            lib = ctypes.CDLL(str(bundled_cache / lib_file))
            # Retain CDLL reference permanently so GC never unloads the native grammar library.
            _LOADED_LIBS[lib_file] = lib

        fn = getattr(lib, symbol)
        fn.restype = ctypes.c_void_p
        ptr = fn()
        if not ptr:
            raise RuntimeError(f"Grammar symbol '{symbol}' returned NULL pointer for '{language}'")

        py_capsule_new = ctypes.pythonapi.PyCapsule_New
        py_capsule_new.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_void_p]
        py_capsule_new.restype = ctypes.py_object
        capsule = py_capsule_new(ptr, b"tree_sitter.Language", None)
        lang_obj = Language(capsule)
        _LOADED_LANGS[language] = lang_obj
        return lang_obj


def _resolve_language(language: str) -> Any:
    bundled_cache = _get_bundled_ts_cache_dir()
    if bundled_cache is not None:
        return _load_frozen_language(bundled_cache, language)
    from tree_sitter_language_pack import get_language

    return get_language(language)


def get_ts_parser(language: str) -> Parser:
    """Thread-local cached tree-sitter Parser backed by bundled grammars or tree_sitter_language_pack."""
    cache = getattr(_PARSER_LOCAL, "parsers", None)
    if cache is None:
        cache = {}
        _PARSER_LOCAL.parsers = cache
    parser = cache.get(language)
    if parser is None:
        lang = _resolve_language(language)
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
