#!/usr/bin/env python3
"""Terminal output helpers.

The orchestrator prints a lot of short status lines that a user has to scan.
This module gives those lines one consistent shape: a status marker, an
aligned label and a value. Colour is added only when the output is a terminal
and only where it carries meaning (ok / missing / optional). Everything stays
readable when colour is unavailable, when the output is piped into a file, or
when NO_COLOR is set.
"""

from __future__ import annotations

import os
import sys

RESET = "\033[0m"
BOLD = "\033[1m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
RED = "\033[31m"
CYAN = "\033[36m"

_ENABLED: bool | None = None

# Status markers. Short enough to keep the label column readable.
OK = "OK"
MISSING = "FEHLT"
OPTIONAL = "INFO"


def colour_enabled(stream=None) -> bool:
    """True when ANSI colour may be written to ``stream`` (default stdout)."""
    global _ENABLED
    if stream is None:
        if _ENABLED is None:
            _ENABLED = _detect(sys.stdout)
        return _ENABLED
    return _detect(stream)


def _detect(stream) -> bool:
    if os.getenv("NO_COLOR"):
        return False
    try:
        return bool(stream.isatty())
    except (AttributeError, ValueError):
        return False


def paint(text: str, colour: str, stream=None) -> str:
    """Wrap ``text`` in ``colour`` when the terminal supports it."""
    if not colour_enabled(stream):
        return text
    return f"{colour}{text}{RESET}"


def status_marker(status: str) -> str:
    """Render a status marker in its own colour."""
    if status == OK:
        return paint(f"[{OK}]", GREEN)
    if status == MISSING:
        return paint(f"[{MISSING}]", RED)
    return paint(f"[{OPTIONAL}]", YELLOW)


def heading(text: str) -> str:
    return paint(text, BOLD)


def rule(char: str = "=", width: int = 70) -> str:
    return char * width


def field(label: str, value: str, label_width: int = 30) -> str:
    """Render ``label`` and ``value`` in two aligned columns.

    The dots make the gap between label and value easy to follow when several
    fields are stacked, which is what the doctor output does.
    """
    label = label.strip()
    dots = "." * max(3, label_width - len(label))
    return f"  {label} {dots} {value}"


def remedy(text: str) -> str:
    """Render a remedy line that belongs to the check above it."""
    return f"      -> {paint(text, CYAN)}"


def error_prefix(text: str = "ERROR:") -> str:
    """Render an error marker on stderr so failures stand out from progress."""
    return paint(text, RED, sys.stderr)
