#!/usr/bin/env python3
"""Defensive file and JSON helpers shared by all orchestrator components.

Rules enforced here:
- all text I/O is UTF-8 (Windows default locales corrupt umlauts and emoji)
- writes are atomic (temp file in the same directory + os.replace)
- state files are never written through a symlink escaping the workspace
- every read and write is size limited
- malformed JSON degrades to a default instead of crashing the CLI
"""

import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any, Iterable, List, Optional

import orchestrator_config as config

# --- Secret redaction ------------------------------------------------------
_KEY_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"AIza[0-9A-Za-z_\-]{30,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"xox[baprs]-[A-Za-z0-9\-]{10,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"Bearer\s+[A-Za-z0-9._\-]{16,}", re.IGNORECASE),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
]
_ASSIGNMENT_PATTERN = re.compile(
    r"(?i)\b(api[_-]?key|secret|token|password|passwd|credential)(\s*[:=]\s*)"
    r"(['\"]?)([^\s'\"]{6,})\3"
)
REDACTED = "[REDACTED]"


def redact_secrets(text: Any) -> str:
    """Strip credential-looking substrings before logging or persisting them."""
    if text is None:
        return ""
    if not isinstance(text, str):
        text = str(text)
    cleaned = text
    for pattern in _KEY_PATTERNS:
        cleaned = pattern.sub(REDACTED, cleaned)
    cleaned = _ASSIGNMENT_PATTERN.sub(
        lambda m: f"{m.group(1)}{m.group(2)}{m.group(3)}{REDACTED}{m.group(3)}", cleaned
    )
    return cleaned


def short(text: Any, limit: int) -> str:
    """Redacted, length-limited representation for logs and console output."""
    cleaned = redact_secrets(text)
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: max(limit - 3, 0)] + "..."


# --- Path safety -----------------------------------------------------------
def is_safe_write_target(path: Path) -> bool:
    """Refuse to write through a symlink or into an unexpected special file.

    A symlink planted in the working directory would otherwise redirect state
    file writes (PROMPT.md, @fix_plan.md, hint file) outside the project.
    """
    try:
        if path.is_symlink():
            return False
        if path.exists() and not path.is_file():
            return False
    except OSError:
        return False
    return True


def resolve_inside(base: Path, candidate: str) -> Path:
    """Join and verify that `candidate` stays inside `base` (no traversal)."""
    base_resolved = base.resolve()
    target = (base / candidate).resolve()
    if os.path.commonpath([str(base_resolved), str(target)]) != str(base_resolved):
        raise ValueError(f"Pfad verlaesst den Arbeitsbereich: {candidate}")
    return target


# --- Reads -----------------------------------------------------------------
def read_text_limited(path: Path, max_bytes: int = config.MAX_STATUS_BYTES) -> Optional[str]:
    """Read UTF-8 text, capped by byte count. Returns None when unreadable."""
    try:
        if not path.exists() or not path.is_file():
            return None
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read(max_bytes)
    except OSError:
        return None


def load_file_if_exists(path: Path, placeholder: str = "[Datei existiert nicht]") -> str:
    content = read_text_limited(path, config.MAX_PLAN_BYTES)
    return placeholder if content is None else content


def load_json(path: Path, default: Any = None) -> Any:
    """Tolerant JSON read: corrupt or unreadable files fall back to `default`."""
    fallback = {} if default is None else default
    raw = read_text_limited(path, config.MAX_STATUS_BYTES)
    if raw is None or not raw.strip():
        return fallback
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        print(f"WARN: ignoring malformed JSON in {path}: {exc}", file=sys.stderr)
        return fallback


def load_jsonl_tail(path: Path, limit: int = 100) -> List[Any]:
    """Return the last `limit` valid JSON records of a JSONL file.

    Malformed lines are skipped instead of aborting the whole command, and the
    file is streamed with a bounded window (no full read into memory).
    """
    from collections import deque

    records: deque = deque(maxlen=max(limit, 0))
    try:
        if not path.exists() or not path.is_file():
            return []
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    except OSError:
        return []
    return list(records)


def load_jsonl(path: Path, max_records: int = config.MAX_EVENT_COUNT) -> List[Any]:
    """Load a JSONL file streamed and bounded, skipping malformed lines."""
    records: List[Any] = []
    try:
        if not path.exists() or not path.is_file():
            return []
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if len(records) >= max_records:
                    break
                line = line.strip()
                if not line:
                    continue
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    except OSError:
        return records
    return records


def count_lines(path: Path, cap: int = config.MAX_EVENT_COUNT) -> int:
    total = 0
    try:
        if not path.exists() or not path.is_file():
            return 0
        with open(path, "rb") as handle:
            for _ in handle:
                total += 1
                if total >= cap:
                    break
    except OSError:
        return total
    return total


# --- Writes ----------------------------------------------------------------
def atomic_write_text(
    path: Path,
    content: str,
    max_bytes: int = config.MAX_PLAN_BYTES,
) -> None:
    """Write text atomically, UTF-8 encoded, size capped, never through symlinks."""
    if not is_safe_write_target(path):
        raise OSError(f"refusing to write unsafe path: {path}")
    data = content.encode("utf-8")
    if len(data) > max_bytes:
        raise ValueError(f"Inhalt ueberschreitet {max_bytes} Bytes fuer {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        mode="wb", dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp", delete=False
    )
    tmp_path = Path(handle.name)
    try:
        with handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except OSError:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def save_json(path: Path, data: Any, max_bytes: int = config.MAX_STATUS_BYTES) -> None:
    atomic_write_text(path, json.dumps(data, indent=2, ensure_ascii=False), max_bytes)


def append_jsonl(path: Path, records: Iterable[Any], max_line_bytes: int = config.MAX_EVENT_LINE_BYTES) -> int:
    """Append records as one JSON object per line. Returns the number written."""
    path.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    with open(path, "a", encoding="utf-8") as handle:
        for record in records:
            line = json.dumps(record, ensure_ascii=False)
            if len(line.encode("utf-8")) > max_line_bytes:
                line = json.dumps(
                    {"timestamp": record.get("timestamp") if isinstance(record, dict) else None,
                     "truncated": short(record, max_line_bytes // 2)},
                    ensure_ascii=False,
                )
            handle.write(line + "\n")
            written += 1
        handle.flush()
        os.fsync(handle.fileno())
    return written
