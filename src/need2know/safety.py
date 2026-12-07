"""What may pass through run headers, reports and error messages.

Identifiers and settings are constrained to short, plain forms. Anything else is rejected with an
error that names the place (file, line, key), never the value, so a sensitive value can't reach a
run file, a report or a log by way of an identifier, a setting or an error message.
"""
from __future__ import annotations

import re
from typing import Any

from .errors import InputError

# Query, record, field, evidence, role, run and error identifiers.
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:#+=~-]{0,119}$")
# Source and item identifiers: relative paths, optionally with a "#fragment".
_PATH_ID = re.compile(r"^[A-Za-z0-9_.][A-Za-z0-9_.:/#+=~ -]{0,239}$")
_SETTING_KEY = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
_SETTING_STR = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:/+=-]{0,79}$")
_SETTING_URL = re.compile(r"^https?://[A-Za-z0-9.-]+(:[0-9]{1,5})?(/[A-Za-z0-9._~/-]*)?$")
MAX_SETTINGS = 32


def is_id(value: Any) -> bool:
    return isinstance(value, str) and bool(_ID.match(value))


def is_path_id(value: Any) -> bool:
    if not isinstance(value, str) or not _PATH_ID.match(value):
        return False
    parts = value.split("#", 1)[0].split("/")
    return ".." not in parts and not value.startswith("/")


def require_id(value: Any, code: str, where: str) -> str:
    if not is_id(value):
        raise InputError(code, f"{where} is not a valid identifier")
    return value


def require_path_id(value: Any, code: str, where: str) -> str:
    if not is_path_id(value):
        raise InputError(code, f"{where} is not a valid source or item identifier")
    return value


def is_setting_value(value: Any) -> bool:
    if isinstance(value, bool) or value is None:
        return True
    if isinstance(value, (int, float)):
        return True
    if not isinstance(value, str):
        return False
    if "://" in value:
        return bool(_SETTING_URL.match(value))
    return bool(_SETTING_STR.match(value))


def check_settings(settings: Any, code: str, where: str) -> dict[str, Any]:
    """A flat object of plain settings. Login details, query strings and free text are refused."""
    if not isinstance(settings, dict):
        raise InputError(code, f"{where} must be an object of settings")
    if len(settings) > MAX_SETTINGS:
        raise InputError(code, f"{where} has more than {MAX_SETTINGS} settings")
    for key, value in settings.items():
        if not isinstance(key, str) or not _SETTING_KEY.match(key):
            raise InputError(code, f"{where} has a setting name that is not allowed")
        if not is_setting_value(value):
            raise InputError(code, f"{where} setting '{key}' has a value that can't be recorded safely")
    return dict(settings)
