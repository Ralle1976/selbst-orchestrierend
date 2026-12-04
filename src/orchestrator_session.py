#!/usr/bin/env python3
"""Orchestrator use cases that work on the state of the running session.

These commands never call a model: they add a task to the plan, show the
current hint and advise what to do next. They live apart from
``orchestrator_service`` because they answer a different question - not
"what does the model think", but "where does the session stand".
"""

from __future__ import annotations

import sys
from datetime import datetime
from typing import Any, Dict

import orchestrator_config as config
import orchestrator_daemon as daemon
import orchestrator_io as io_utils
import orchestrator_plan as plan_utils
import orchestrator_prompts as prompts
import orchestrator_service as service
import orchestrator_ui as ui


def _emit_event(event: Dict[str, Any]) -> None:
    payload = dict(event)
    payload["timestamp"] = datetime.now().isoformat()
    try:
        io_utils.append_jsonl(config.memory_dir() / "events.jsonl", [payload])
    except OSError as exc:
        print(f"WARN: Event nicht geschrieben: {exc}", file=sys.stderr)


def add_task(task: str) -> int:
    """Add a task to the running session without an LLM round trip."""
    # Redact before the text is persisted: @fix_plan.md is embedded verbatim
    # into the LLM prompts, so a credential in a task would leave the machine.
    cleaned = io_utils.redact_secrets(plan_utils.sanitize_task_text(task))
    if not cleaned:
        ui.error_block("Aufgabenbeschreibung ist leer.")
        return 1

    plan_path = config.FIX_PLAN_FILE
    existing = io_utils.load_file_if_exists(plan_path, "")
    if not existing.strip():
        ui.warn(f"{plan_path} existiert nicht - lege neuen Plan an")

    try:
        updated = plan_utils.add_task_to_plan(existing, cleaned)
    except ValueError as exc:
        ui.error_block("Aufgabe nicht hinzugefuegt.", str(exc))
        return 1

    if existing.strip():
        backup_path = plan_path.with_name(plan_path.name + ".bak")
        try:
            io_utils.atomic_write_text(backup_path, existing, config.MAX_PLAN_BYTES)
        except (OSError, ValueError) as exc:
            ui.error_block("Backup fehlgeschlagen, Plan bleibt unveraendert.", str(exc))
            return 1

    try:
        io_utils.atomic_write_text(plan_path, updated, config.MAX_PLAN_BYTES)
    except (OSError, ValueError) as exc:
        ui.error_block("@fix_plan.md nicht schreibbar.", str(exc))
        return 1

    service.log_decision("add", cleaned[:200], f"plan_bytes:{len(updated)}")
    _emit_event({"action": "orchestrate_add", "task": cleaned})
    ui.ok(f"Aufgabe hinzugefuegt: {cleaned}")
    # The daemon is only told about the change when it is actually running.
    if daemon.daemon_running():
        ui.info("Watch-Daemon erkennt die Aenderung beim naechsten Poll.")
    else:
        ui.remedy("Kein Watch-Daemon aktiv - Start mit: orchestrate watch")
    return 0


def show_hint() -> int:
    """Show the hint the watch daemon left for the current session."""
    content = io_utils.read_text_limited(config.ORCHESTRATOR_HINTS, config.MAX_HINT_BYTES)
    if content:
        print(content)
    else:
        ui.info("Keine Hints vorhanden")
    return 0


def show_template() -> int:
    """Show the plan format the orchestrator asks the model to produce.

    The format is also the contract for a task added during the session, so
    it can be checked without a model and without spending a call.
    """
    print(ui.heading("Plan-Format (@fix_plan.md)"))
    print(ui.rule())
    print()
    print(prompts.FIX_PLAN_TEMPLATE.rstrip())
    print()
    ui.info(f"Moegliche Prioritaeten: {', '.join(prompts.PRIORITIES)}")
    ui.remedy("Ein Task wird mit 'orchestrate add' in die erste Phase eingehaengt.")
    return 0


def suggest_next() -> int:
    """Advise which command to run next, based on the plan and the events."""
    events = service.load_events(30)
    current_plan = io_utils.load_file_if_exists(config.FIX_PLAN_FILE, "")
    completed, pending = plan_utils.count_tasks(current_plan)

    if pending == 0 and completed > 0:
        ui.ok("Alle Tasks erledigt")
        ui.remedy("Naechster Schritt: orchestrate summary")
        return 0
    if completed == 0 and pending == 0:
        ui.info("Keine Tasks gefunden")
        ui.remedy("Naechster Schritt: orchestrate init 'Deine Aufgabe'")
        ui.remedy("Oder einen Task anhaengen: orchestrate add 'Erster Task'")
        return 0

    recent_errors = sum(
        1 for event in events[-10:] if "error" in str(event.get("action", event.get("message", ""))).lower()
    )
    if recent_errors >= 3:
        ui.warn(f"{recent_errors} Fehler in den letzten 10 Events")
        ui.remedy("Naechster Schritt: orchestrate stuck 'Beschreibung'")
        return 0
    if completed > 10 and completed % 10 < 3:
        ui.ok(f"{completed} Tasks erledigt")
        ui.remedy("Naechster Schritt: orchestrate analyze oder orchestrate replan")
        return 0

    ui.info(f"{completed} erledigt, {pending} offen")
    ui.remedy("Naechster Schritt: ralph --monitor")
    return 0
