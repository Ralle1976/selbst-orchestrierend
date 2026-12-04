#!/usr/bin/env python3
"""Terminal output helpers.

Every command line the product prints goes through this module, so all screens
look like one product: the same status markers, the same aligned columns, the
same colours and the same language. Colour is added only when the output is a
terminal and only where it carries meaning (ok / missing / optional).
Everything stays readable when colour is unavailable, when the output is piped
into a file, or when NO_COLOR is set.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path, PurePath
from typing import Sequence, Tuple

RESET = "\033[0m"
BOLD = "\033[1m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
RED = "\033[31m"
CYAN = "\033[36m"

_ENABLED: bool | None = None

# Status markers. Every marker is padded to the same width, so the label
# column behind it stays aligned no matter which check produced the line.
OK = "OK"
MISSING = "FEHLT"
WARN = "WARN"
OPTIONAL = "INFO"

MARKER_WIDTH = 7
LABEL_WIDTH = 34
STEP_WIDTH = 10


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
    """Render a status marker of constant width."""
    if status == OK:
        return paint(f"[{OK}]".ljust(MARKER_WIDTH), GREEN)
    if status == MISSING:
        return paint(f"[{MISSING}]".ljust(MARKER_WIDTH), RED)
    if status == WARN:
        return paint(f"[{WARN}]".ljust(MARKER_WIDTH), YELLOW)
    return paint(f"[{OPTIONAL}]".ljust(MARKER_WIDTH), CYAN)


def heading(text: str) -> str:
    return paint(text, BOLD)


def rule(char: str = "=", width: int = 70) -> str:
    return char * width


def field(label: str, value: str, label_width: int = LABEL_WIDTH) -> str:
    """Render ``label`` and ``value`` as two aligned columns.

    The dots make the gap between label and value easy to follow when several
    fields are stacked, which is what the doctor and the provider status do.
    """
    label = label.strip()
    dots = "." * max(3, label_width - len(label))
    return f"{label} {dots} {value}"


def remedy(text: str) -> None:
    """Print a remedy line that belongs to the line above it.

    The indent matches the text column behind the status markers, so a remedy
    reads as belonging to the line above it.
    """
    print(f"{' ' * (2 + MARKER_WIDTH + 2)}-> {paint(text, CYAN)}")


def ok(message: str) -> None:
    """Print a successful step in the shared status format."""
    print(f"  {status_marker(OK)}  {message}")


def info(message: str) -> None:
    """Print a neutral status line in the shared status format."""
    print(f"  {status_marker(OPTIONAL)}  {message}")


def warn(message: str) -> None:
    """Print a partial-failure line in the shared status format."""
    print(f"  {status_marker(WARN)}  {message}")


def display_path(path) -> str:
    """Shorten a filesystem path so it can be shown to a user.

    A full absolute path puts the user's home directory into the output and
    makes the line hard to read. Paths below the home directory become
    ``~/...``; every other path keeps its last two segments only.
    """
    text = str(path)
    try:
        home = Path.home()
    except (RuntimeError, OSError):
        home = None

    if home is not None:
        try:
            relative = Path(text).relative_to(home)
        except ValueError:
            relative = None
        if relative is not None:
            if str(relative) == ".":
                return "~"
            return "~/" + relative.as_posix()

    parts = PurePath(text).parts
    if len(parts) <= 2:
        return text
    return ".../" + "/".join(parts[-2:])


def error_block(
    consequence: str,
    cause: str = "",
    steps: Sequence[Tuple[str, str]] = (),
) -> None:
    """Print one error block: what happened, why, and what to do next.

    The block goes to stderr, but stdout is flushed first, so a failure never
    appears before the progress line that caused it.
    """
    sys.stdout.flush()
    # The block goes to stderr, so the colour decision has to follow stderr.
    marker = paint(f"[{MISSING}]".ljust(MARKER_WIDTH), RED, sys.stderr)
    print(f"  {marker}  {consequence}", file=sys.stderr)
    # The details sit in the text column behind the marker, the same column
    # every other remedy of the product uses.
    indent = " " * (2 + MARKER_WIDTH + 2)
    if cause:
        print(f"{indent}{'Ursache':<{STEP_WIDTH}}: {cause}", file=sys.stderr)
    for label, value in steps:
        # The "-> " prefix costs three columns, so the label is padded
        # shorter: every value stays in the same column as the cause.
        step = f"{label:<{STEP_WIDTH - 3}}: {value}"
        print(f"{indent}-> {paint(step, CYAN, sys.stderr)}", file=sys.stderr)
