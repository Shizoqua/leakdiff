"""Input errors. Messages name files, lines, keys and identifiers, never values or content."""
from __future__ import annotations


class InputError(Exception):
    """An input that prevents a reliable comparison (exit code 2)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message

    def __str__(self) -> str:
        return f"{self.code}: {self.message}"
