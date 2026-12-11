"""What may pass through run files, reports and error messages.

* **Settings** come from a fixed allowlist. Each key has a type or a set of allowed values; names
  that could carry private text (a model or index name) are stored only as opaque fingerprints.
  Any other key, or a value of the wrong kind, is refused.
* **Identifiers** are short and plain. Sources and items appear only as opaque IDs derived from
  their paths, so a file name never reaches a run file or a report.
* **Errors** name the place (file, line, key), never the value.
"""
from __future__ import annotations

import hashlib
import hmac
import re
from typing import Any

from .errors import InputError

# Query, record, field, evidence, role, run and error identifiers.
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:#+=~-]{0,119}$")
# Paths as written in labels (never written to runs or reports).
_PATH = re.compile(r"^[^\x00-\x1f]{1,1024}$")
# Opaque source and item identifiers as stored in runs.
_SOURCE_ID = re.compile(r"^s-[0-9a-f]{16}$")
_ITEM_ID = re.compile(r"^s-[0-9a-f]{16}#[A-Za-z0-9_.:~=+-]{1,40}$")
_ITEM_SUFFIX = re.compile(r"^[A-Za-z0-9_.:~=+-]{1,40}$")
_TEXT_ITEM_ID = re.compile(r"^t#[A-Za-z0-9_.:~=+-]{1,40}$")
_FINGERPRINT = re.compile(r"^fp-[0-9a-f]{16}$")

RETRIEVERS = frozenset({"hermes-scout", "scout_keyword", "scout_semantic", "scout_hybrid", "grep", "random",
                        "nothing", "bm25", "dense", "hybrid", "fixture", "other"})

# key -> (kind, details). Kinds: "int" (min, max, nullable), "bool", "enum" (values), "fingerprint".
SETTINGS: dict[str, tuple[str, Any]] = {
    "retriever": ("enum", RETRIEVERS),
    "ranking": ("enum", frozenset({"hybrid", "semantic", "keyword"})),
    "regime": ("enum", frozenset({"k", "budget"})),
    "source": ("enum", frozenset({"stagec-frozen-v1"})),
    "chunk_chars": ("int", (1, 10_000_000, True)),
    "top_k": ("int", (1, 100_000, False)),
    "budget_chars": ("int", (1, 100_000_000, False)),
    "context_budget_chars": ("int", (1, 100_000_000, False)),
    "setting": ("int", (0, 100_000_000, False)),
    "role_filter": ("bool", None),
    "rerank": ("bool", None),
    "embedding_model": ("fingerprint", None),
    "index": ("fingerprint", None),
}


def fingerprint(value: str) -> str:
    """An opaque stand-in for a name: equal names give equal fingerprints, the name itself is not kept."""
    return "fp-" + hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]


def is_id(value: Any) -> bool:
    return isinstance(value, str) and bool(_ID.match(value))


def is_path(value: Any) -> bool:
    if not isinstance(value, str) or not _PATH.match(value):
        return False
    parts = value.split("/")
    return ".." not in parts and not value.startswith("/")


def is_source_id(value: Any) -> bool:
    return isinstance(value, str) and bool(_SOURCE_ID.match(value))


def is_item_id(value: Any) -> bool:
    return isinstance(value, str) and bool(_ITEM_ID.match(value))


def is_text_item_id(value: Any) -> bool:
    """The ID of a text-only item: ``t#`` and a suffix. It has no source."""
    return isinstance(value, str) and bool(_TEXT_ITEM_ID.match(value))


def source_id(path: str, key: str) -> str:
    """Opaque ID for a source path, keyed by the labels digest so it is stable for one labels file.

    It hides the name from a casual reader of runs and reports. It is not a secret: the key is the
    labels digest, which every run and report prints, so anyone with a run or report can test a
    guessed file name. That is also how a team maps an ID back to its file locally.
    """
    digest = hmac.new(bytes.fromhex(key), path.encode("utf-8"), hashlib.sha256).hexdigest()
    return "s-" + digest[:16]


def item_id(source: str | None, suffix: str | None, rank: int) -> str:
    """``<source ID>#<suffix>``, or ``t#<suffix>`` for a text-only item."""
    tail = suffix if suffix and _ITEM_SUFFIX.match(suffix) else f"r{rank}"
    return f"{source if source is not None else 't'}#{tail}"


def require_id(value: Any, code: str, where: str) -> str:
    if not is_id(value):
        raise InputError(code, f"{where} is not a valid identifier")
    return value


def _check_value(key: str, value: Any) -> bool:
    kind, detail = SETTINGS[key]
    if kind == "enum":
        return isinstance(value, str) and value in detail
    if kind == "bool":
        return isinstance(value, bool)
    if kind == "int":
        lo, hi, nullable = detail
        if value is None:
            return nullable
        return isinstance(value, int) and not isinstance(value, bool) and lo <= value <= hi
    if kind == "fingerprint":
        return isinstance(value, str) and bool(_FINGERPRINT.match(value))
    return False


def check_settings(settings: Any, code: str, where: str) -> dict[str, Any]:
    """Validate stored settings: allowlisted keys, each value of its declared kind."""
    if not isinstance(settings, dict):
        raise InputError(code, f"{where} must be an object of settings")
    for key, value in settings.items():
        if key not in SETTINGS:
            raise InputError(code, f"{where} has a setting the run format doesn't record")
        if not _check_value(key, value):
            raise InputError(code, f"{where} setting '{key}' has a value of the wrong kind")
    return dict(settings)


def export_settings(raw: dict[str, Any], code: str, where: str) -> dict[str, Any]:
    """Turn settings given by a user or a tool into storable ones: names become fingerprints, text
    forms of numbers and booleans are converted, and anything outside the allowlist is refused."""
    out: dict[str, Any] = {}
    for key, value in raw.items():
        if key not in SETTINGS:
            raise InputError(code, f"{where} has a setting the run format doesn't record (allowed: "
                                   f"{', '.join(sorted(SETTINGS))})")
        kind, _ = SETTINGS[key]
        if kind == "fingerprint" and isinstance(value, str) and not _FINGERPRINT.match(value):
            value = fingerprint(value)
        elif kind == "int" and isinstance(value, str) and value.isdigit():
            value = int(value)
        elif kind == "bool" and isinstance(value, str) and value.lower() in ("true", "false"):
            value = value.lower() == "true"
        if not _check_value(key, value):
            raise InputError(code, f"{where} setting '{key}' has a value of the wrong kind")
        out[key] = value
    return out
