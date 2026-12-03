#!/usr/bin/env python3
"""Shared memory interface for the multi-agent architecture.

Usage:
    python3 memory_interface.py write <key> <value>
    python3 memory_interface.py read <key>
    python3 memory_interface.py event <json_event>
    python3 memory_interface.py context [max_tokens]
    python3 memory_interface.py consolidate
    python3 memory_interface.py status

State lives in ``$ORCHESTRATOR_MEMORY_DIR`` (default ``~/.claude-memory``).
All reads tolerate corrupt files, all writes are atomic, and everything is
UTF-8 so umlauts and emoji survive on Windows.
"""

import json
import sys
from datetime import datetime
from typing import Any, Optional

import orchestrator_config as config
import orchestrator_io as io_utils


def _memory_dir():
    return config.memory_dir()


def _knowledge_file():
    return _memory_dir() / "knowledge.json"


def _events_file():
    return _memory_dir() / "events.jsonl"


def _summaries_file():
    return _memory_dir() / "summaries.json"


def _flag_file():
    return _memory_dir() / ".needs_consolidation"


def write_knowledge(key: str, value: Any) -> None:
    """Write key-value to the knowledge store."""
    knowledge = io_utils.load_json(_knowledge_file(), {})
    if not isinstance(knowledge, dict):
        knowledge = {}
    previous = knowledge.get(key)
    version = previous.get("version", 0) if isinstance(previous, dict) else 0
    knowledge[key] = {
        "value": io_utils.redact_secrets(value),
        "updated": datetime.now().isoformat(),
        "version": version + 1,
    }
    io_utils.save_json(_knowledge_file(), knowledge)
    print(json.dumps({"success": True, "key": key}))


def read_knowledge(key: str) -> Optional[Any]:
    """Read a value from the knowledge store."""
    knowledge = io_utils.load_json(_knowledge_file(), {})
    if isinstance(knowledge, dict) and key in knowledge:
        entry = knowledge[key]
        value = entry.get("value") if isinstance(entry, dict) else entry
        print(json.dumps({"success": True, "value": value}, ensure_ascii=False))
        return value
    print(json.dumps({"success": False, "error": f"Key '{key}' not found"}))
    return None


def append_event(event_json: str) -> None:
    """Append an event to the chronological log (secrets redacted)."""
    cleaned = io_utils.short(event_json, config.MAX_EVENT_LINE_BYTES)
    try:
        event = json.loads(cleaned)
    except (json.JSONDecodeError, ValueError):
        event = {"message": cleaned}

    if not isinstance(event, dict):
        event = {"message": event}
    event["timestamp"] = datetime.now().isoformat()

    io_utils.append_jsonl(_events_file(), [event])

    event_count = io_utils.count_lines(_events_file())
    summaries = io_utils.load_json(_summaries_file(), {"last_event_count": 0})
    last_count = summaries.get("last_event_count", 0) if isinstance(summaries, dict) else 0
    try:
        last_count = int(last_count)
    except (TypeError, ValueError):
        last_count = 0

    if event_count - last_count >= 10:
        try:
            _flag_file().parent.mkdir(parents=True, exist_ok=True)
            _flag_file().touch()
        except OSError as exc:
            print(f"WARN: consolidation flag not set: {exc}", file=sys.stderr)

    print(json.dumps({"success": True, "event_count": event_count}))


def _knowledge_lines() -> list:
    knowledge = io_utils.load_json(_knowledge_file(), {})
    if not isinstance(knowledge, dict):
        return []
    lines = []
    for key, data in list(knowledge.items())[:20]:
        value = data.get("value", data) if isinstance(data, dict) else data
        lines.append(f"- {key}: {io_utils.short(value, 500)}")
    return lines


def get_context(max_tokens: int = 4000) -> str:
    """Return consolidated context for agents, budgeted by approximate tokens."""
    context_parts = []

    summaries = io_utils.load_json(_summaries_file(), {})
    if isinstance(summaries, dict) and summaries.get("latest_summary"):
        context_parts.append(f"## Session Summary\n{summaries['latest_summary']}")

    knowledge_lines = _knowledge_lines()
    if knowledge_lines:
        context_parts.append("## Current Knowledge\n" + "\n".join(knowledge_lines))

    events = io_utils.load_jsonl_tail(_events_file(), 20)
    if events:
        lines = []
        for event in events:
            stamp = str(event.get("timestamp", ""))[:16]
            message = event.get("message", event.get("action", str(event)))
            lines.append(f"- [{stamp}] {io_utils.short(message, 300)}")
        context_parts.append("## Recent Events\n" + "\n".join(lines))

    context = "\n\n".join(context_parts)
    budget = max_tokens * config.CHARS_PER_TOKEN
    if len(context) > budget:
        context = context[:budget] + "\n...[truncated]"

    print(context)
    return context


def request_consolidation() -> None:
    """Request an LLM consolidation run."""
    _memory_dir().mkdir(parents=True, exist_ok=True)
    _flag_file().touch()
    print(json.dumps({
        "success": True,
        "message": "Consolidation requested",
        "flag_path": str(_flag_file()),
    }))


def show_status() -> None:
    """Show memory status."""
    _memory_dir().mkdir(parents=True, exist_ok=True)
    knowledge = io_utils.load_json(_knowledge_file(), {})
    summaries = io_utils.load_json(_summaries_file(), {})
    if not isinstance(summaries, dict):
        summaries = {}
    event_count = io_utils.count_lines(_events_file())
    last_count = summaries.get("last_event_count", 0)
    try:
        last_count = int(last_count)
    except (TypeError, ValueError):
        last_count = 0

    status = {
        "memory_dir": str(_memory_dir()),
        "event_count": event_count,
        "knowledge_keys": len(knowledge) if isinstance(knowledge, dict) else 0,
        "last_consolidation": summaries.get("last_consolidated"),
        "events_since_consolidation": max(event_count - last_count, 0),
        "needs_consolidation": _flag_file().exists(),
        "knowledge_preview": list(knowledge.keys())[:10] if isinstance(knowledge, dict) else [],
    }
    print(json.dumps(status, indent=2, ensure_ascii=False))


def parse_max_tokens(raw: Optional[str]) -> int:
    """Validate the context budget argument (1 .. 100000 tokens)."""
    if raw is None:
        return 4000
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise ValueError("max_tokens must be an integer")
    if not 1 <= value <= 100_000:
        raise ValueError("max_tokens must be between 1 and 100000")
    return value


def main(argv=None) -> int:
    args = list(sys.argv if argv is None else argv)
    if len(args) < 2:
        print(__doc__)
        return 1

    cmd = args[1]

    if cmd == "write" and len(args) >= 4:
        write_knowledge(args[2], args[3])
    elif cmd == "read" and len(args) >= 3:
        read_knowledge(args[2])
    elif cmd == "event" and len(args) >= 3:
        append_event(args[2])
    elif cmd == "context":
        try:
            max_tokens = parse_max_tokens(args[2] if len(args) >= 3 else None)
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        get_context(max_tokens)
    elif cmd == "consolidate":
        request_consolidation()
    elif cmd == "status":
        show_status()
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    import orchestrator_cli_client as llm

    llm.ensure_utf8_stdio()
    raise SystemExit(main())
