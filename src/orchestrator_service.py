#!/usr/bin/env python3
"""Orchestrator use cases: plan, analyse, replan, help, summarise, add, hint.

All LLM interaction goes through ``orchestrator_cli_client``, all file access
through ``orchestrator_io``. Nothing here talks to the network directly.
"""

import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

import orchestrator_cli_client as llm
import orchestrator_config as config
import orchestrator_io as io_utils
import orchestrator_plan as plan_utils
import orchestrator_prompts as prompts
import orchestrator_ui as ui


# --- Context gathering -----------------------------------------------------
def load_events(limit: int = 100) -> List[Dict[str, Any]]:
    records = io_utils.load_jsonl_tail(config.memory_dir() / "events.jsonl", limit)
    return [r for r in records if isinstance(r, dict)]


def load_knowledge() -> Dict[str, Any]:
    data = io_utils.load_json(config.memory_dir() / "knowledge.json", {})
    return data if isinstance(data, dict) else {}


def log_decision(action: str, input_summary: str, output_summary: str) -> None:
    """Persist a decision with credentials redacted."""
    record = {
        "timestamp": datetime.now().isoformat(),
        "action": action,
        "input": io_utils.short(input_summary, 500),
        "output": io_utils.short(output_summary, 500),
    }
    try:
        io_utils.append_jsonl(config.memory_dir() / "orchestrator_decisions.jsonl", [record])
    except OSError as exc:
        print(f"WARN: could not write decision log: {exc}", file=sys.stderr)


def format_events(events: List[Dict[str, Any]], limit: int, detailed: bool = False) -> str:
    if not events:
        return "Keine Events"
    lines = []
    for event in events[-limit:] if limit else events:
        stamp = str(event.get("timestamp", ""))[:16]
        if detailed:
            body = io_utils.short(event, 100)
        else:
            body = io_utils.short(event.get("action", str(event)[:50]), 80)
        lines.append(f"[{stamp}] {body}")
    return "\n".join(lines)


def is_running_inside_claude() -> bool:
    """Detect an orchestrator call from inside an agent session."""
    indicators = [
        os.getenv("CLAUDE_CODE_SESSION"),
        os.getenv("CLAUDE_CONVERSATION_ID"),
        "claude" in os.getenv("_", "").lower(),
    ]
    return any(indicators)


def _write_state_file(path: Path, content: str, max_bytes: int) -> None:
    try:
        io_utils.atomic_write_text(path, content, max_bytes)
    except (OSError, ValueError) as exc:
        print(f"ERROR: {path} konnte nicht geschrieben werden: {exc}", file=sys.stderr)
        raise


def _emit_event(event: Dict[str, Any]) -> None:
    payload = dict(event)
    payload["timestamp"] = datetime.now().isoformat()
    try:
        io_utils.append_jsonl(config.memory_dir() / "events.jsonl", [payload])
    except OSError as exc:
        print(f"WARN: Event nicht geschrieben: {exc}", file=sys.stderr)


# --- Use cases -------------------------------------------------------------
def init_task(user_task: str) -> int:
    """Create PROMPT.md and @fix_plan.md from an LLM plan for `user_task`."""
    if is_running_inside_claude():
        print("\n" + "=" * 60)
        print("WARNUNG: 'orchestrate init' laeuft INNERHALB einer Agent-Session!")
        print("=" * 60)
        print("Empfohlener Workflow: in einem normalen Terminal ausfuehren,")
        print("danach 'ralph --monitor' starten.\n")

    print(f"Initialisiere Aufgabe: {io_utils.short(user_task, 100)}")

    knowledge = load_knowledge()
    events = load_events(50)

    context_summary = ""
    if knowledge:
        context_summary += "## Bekanntes Wissen\n"
        for key, value in list(knowledge.items())[:10]:
            entry = value.get("value", value) if isinstance(value, dict) else value
            context_summary += f"- {key}: {io_utils.short(entry, 200)}\n"
    if events:
        context_summary += "\n## Letzte Events\n"
        context_summary += "\n".join(
            f"- {str(e.get('timestamp', ''))[:16]}: {io_utils.short(e.get('action', str(e)[:50]), 80)}"
            for e in events[-10:]
        )

    response = llm.call_llm(
        prompts.init_prompt(user_task, context_summary or "Keine vorherigen Informationen."),
        "gemini-2.0-flash",
    )
    if not response:
        print(f"{ui.error_prefix('ABBRUCH:')} Initialisierung ohne PROMPT.md / @fix_plan.md.", file=sys.stderr)
        return 1

    prompt_md = plan_utils.extract_between(
        response, "---PROMPT_MD_START---", "---PROMPT_MD_END---", config.MAX_PROMPT_BYTES
    )
    fix_plan = plan_utils.extract_between(
        response, "---FIX_PLAN_START---", "---FIX_PLAN_END---", config.MAX_PLAN_BYTES
    )

    if prompt_md:
        if context_summary and "## Kontext aus vorherigen Sessions" not in prompt_md:
            prompt_md = _insert_context(prompt_md, context_summary)
            print("Session-Kontext in PROMPT.md eingefuegt")
        _write_state_file(config.PROMPT_FILE, prompt_md, config.MAX_PROMPT_BYTES)
        print(f"PROMPT.md erstellt ({len(prompt_md)} Zeichen)")
    else:
        print("WARN: PROMPT.md konnte nicht extrahiert werden")
        print("Raw response (first 500 chars):", io_utils.short(response, 500))

    if fix_plan:
        _write_state_file(config.FIX_PLAN_FILE, fix_plan, config.MAX_PLAN_BYTES)
        print(f"@fix_plan.md erstellt ({len(fix_plan)} Zeichen)")
    else:
        print("WARN: @fix_plan.md konnte nicht extrahiert werden")

    log_decision("init", user_task[:200], f"prompt_md:{len(prompt_md)}, fix_plan:{len(fix_plan)}")
    print(f"\nMemory-Status: {len(events)} Events, {len(knowledge)} Knowledge-Eintraege")
    print("Bereit! Starte mit: ralph --monitor")
    return 0 if prompt_md or fix_plan else 1


def _insert_context(prompt_md: str, context_summary: str) -> str:
    lines = prompt_md.split("\n")
    insert_pos = min(2, len(lines))
    for index, line in enumerate(lines):
        if line.startswith("## "):
            insert_pos = index
            break
    lines.insert(insert_pos, f"\n## Kontext aus vorherigen Sessions\n{context_summary}\n")
    return "\n".join(lines)


def analyze_situation() -> int:
    print("Analysiere aktuelle Situation...")
    events = load_events(100)
    fix_plan = io_utils.load_file_if_exists(config.FIX_PLAN_FILE)
    completed, pending = plan_utils.count_tasks(fix_plan)

    response = llm.call_llm(
        prompts.analyze_prompt(fix_plan, completed, pending, format_events(events, 30, detailed=True))
    )
    if not response:
        print(f"{ui.error_prefix('ABBRUCH:')} Analyse nicht ausgefuehrt.", file=sys.stderr)
        return 1
    print("\n" + "=" * 60)
    print("LLM ANALYSE:")
    print("=" * 60)
    print(response)
    log_decision("analyze", f"completed:{completed}, pending:{pending}", response[:200])
    return 0


def replan() -> int:
    print("Re-priorisiere @fix_plan.md...")
    events = load_events(100)
    current_plan = io_utils.load_file_if_exists(config.FIX_PLAN_FILE, "")

    response = llm.call_llm(prompts.replan_prompt(current_plan, format_events(events, 30)))
    if not response:
        print(f"{ui.error_prefix('ABBRUCH:')} @fix_plan.md nicht geaendert.", file=sys.stderr)
        return 1
    if not plan_utils.looks_like_plan(response):
        print("WARN: Antwort sieht nicht wie ein Task-Plan aus - @fix_plan.md bleibt unveraendert")
        print(io_utils.short(response, 500))
        return 1
    try:
        io_utils.atomic_write_text(config.FIX_PLAN_FILE, response, config.MAX_PLAN_BYTES)
    except (OSError, ValueError) as exc:
        print(f"ERROR: @fix_plan.md nicht schreibbar: {exc}", file=sys.stderr)
        return 1
    print("@fix_plan.md aktualisiert")
    log_decision("replan", current_plan[:200], response[:200])
    return 0


def handle_stuck(error_description: str) -> int:
    print(f"Analysiere Blocker: {io_utils.short(error_description, 100)}")
    events = load_events(50)
    current_plan = io_utils.load_file_if_exists(config.FIX_PLAN_FILE)

    response = llm.call_llm(
        prompts.stuck_prompt(error_description, current_plan, format_events(events, 20, detailed=True))
    )
    if not response:
        print(f"{ui.error_prefix('ABBRUCH:')} keine Hilfe erstellt.", file=sys.stderr)
        return 1
    print("\n" + "=" * 60)
    print("LLM HILFE:")
    print("=" * 60)
    print(response)
    log_decision("stuck", error_description[:200], response[:200])
    return 0


def generate_summary() -> int:
    print("Erstelle Session-Zusammenfassung...")
    events = load_events(200)
    current_plan = io_utils.load_file_if_exists(config.FIX_PLAN_FILE)
    completed, pending = plan_utils.count_tasks(current_plan)

    response = llm.call_llm(
        prompts.summary_prompt(completed, pending, len(events), format_events(events, 0), current_plan)
    )
    if not response:
        print(f"{ui.error_prefix('ABBRUCH:')} keine Zusammenfassung erstellt.", file=sys.stderr)
        return 1
    print("\n" + "=" * 60)
    print("SESSION ZUSAMMENFASSUNG:")
    print("=" * 60)
    print(response)

    summaries_path = config.memory_dir() / "summaries.json"
    summaries = io_utils.load_json(summaries_path, {"session_summaries": []})
    if not isinstance(summaries, dict):
        summaries = {"session_summaries": []}
    entries = summaries.get("session_summaries")
    if not isinstance(entries, list):
        entries = []
    entries.append({
        "timestamp": datetime.now().isoformat(),
        "summary": response,
        "stats": {"completed": completed, "pending": pending, "events": len(events)},
    })
    summaries["session_summaries"] = entries[-20:]
    try:
        io_utils.save_json(summaries_path, summaries)
    except (OSError, ValueError) as exc:
        print(f"WARN: Zusammenfassung nicht gespeichert: {exc}", file=sys.stderr)
    log_decision("summary", f"completed:{completed}, pending:{pending}", response[:200])
    return 0


def add_task(task: str) -> int:
    """Add a task to the running session without an LLM round trip."""
    # Redact before the text is persisted: @fix_plan.md is embedded verbatim
    # into the LLM prompts, so a credential in a task would leave the machine.
    cleaned = io_utils.redact_secrets(plan_utils.sanitize_task_text(task))
    if not cleaned:
        print("ERROR: Aufgabenbeschreibung ist leer", file=sys.stderr)
        return 1

    plan_path = config.FIX_PLAN_FILE
    existing = io_utils.load_file_if_exists(plan_path, "")
    if not existing.strip():
        print(f"WARN: {plan_path} existiert nicht - lege neuen Plan an")

    try:
        updated = plan_utils.add_task_to_plan(existing, cleaned)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if existing.strip():
        backup_path = plan_path.with_name(plan_path.name + ".bak")
        try:
            io_utils.atomic_write_text(backup_path, existing, config.MAX_PLAN_BYTES)
        except (OSError, ValueError) as exc:
            print(f"ERROR: Backup fehlgeschlagen, Plan bleibt unveraendert: {exc}", file=sys.stderr)
            return 1

    try:
        io_utils.atomic_write_text(plan_path, updated, config.MAX_PLAN_BYTES)
    except (OSError, ValueError) as exc:
        print(f"ERROR: @fix_plan.md nicht schreibbar: {exc}", file=sys.stderr)
        return 1

    log_decision("add", cleaned[:200], f"plan_bytes:{len(updated)}")
    _emit_event({"action": "orchestrate_add", "task": cleaned})
    print(f"Aufgabe hinzugefuegt: {cleaned}")
    # The daemon is only told about the change when it is actually running.
    # Imported lazily: orchestrator_watch imports this module.
    from orchestrator_watch import daemon_running

    if daemon_running():
        print("Watch-Daemon erkennt die Aenderung beim naechsten Poll.")
    else:
        print("Hinweis: kein Watch-Daemon aktiv - Start mit 'orchestrate watch'.")
    return 0


def show_hint() -> int:
    content = io_utils.read_text_limited(config.ORCHESTRATOR_HINTS, config.MAX_HINT_BYTES)
    print(content if content else "Keine Hints vorhanden")
    return 0


def suggest_next() -> int:
    events = load_events(30)
    current_plan = io_utils.load_file_if_exists(config.FIX_PLAN_FILE, "")
    completed, pending = plan_utils.count_tasks(current_plan)

    if pending == 0 and completed > 0:
        print("Alle Tasks erledigt! Empfehlung: summary")
        return 0
    if completed == 0 and pending == 0:
        print("Keine Tasks gefunden. Empfehlung: init 'Deine Aufgabe'")
        return 0

    recent_errors = sum(
        1 for event in events[-10:] if "error" in str(event.get("action", event.get("message", ""))).lower()
    )
    if recent_errors >= 3:
        print(f"WARN: {recent_errors} Fehler in letzten 10 Events. Empfehlung: stuck 'Beschreibung'")
        return 0
    if completed > 10 and completed % 10 < 3:
        print(f"{completed} Tasks erledigt. Empfehlung: analyze oder replan")
        return 0

    print(f"Status: {completed} erledigt, {pending} offen. Weiter mit: ralph --monitor")
    return 0
