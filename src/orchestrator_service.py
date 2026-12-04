#!/usr/bin/env python3
"""Orchestrator use cases: plan, analyse, replan, help, summarise, add, hint.

All LLM interaction goes through ``orchestrator_cli_client``, all file access
through ``orchestrator_io``. Nothing here talks to the network directly.
"""

import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import orchestrator_cli_client as llm
import orchestrator_config as config
import orchestrator_io as io_utils
import orchestrator_plan as plan_utils
import orchestrator_prompts as prompts
import orchestrator_ui as ui


# --- Output helpers --------------------------------------------------------
def _ask_llm(prompt: str, consequence: str, model: str = "gemini-2.0-flash") -> Optional[str]:
    """Call the model and return its answer, or None after one error block.

    The failure is shown once, as a block that carries the consequence, the
    cause and the remedy. Nothing else prints the same failure again.
    """
    try:
        answer = llm.call_llm(prompt, model)
    except llm.LlmError as exc:
        ui.error_block(consequence, exc.cause, exc.steps)
        return None
    if answer is None:
        ui.error_block(consequence, "Der Provider hat keine verwertbare Antwort geliefert.")
        return None
    return answer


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

    response = _ask_llm(
        prompts.init_prompt(user_task, context_summary or "Keine vorherigen Informationen."),
        "Initialisierung ohne PROMPT.md / @fix_plan.md.",
    )
    if not response:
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
            ui.info("Session-Kontext in PROMPT.md eingefuegt")
        _write_state_file(config.PROMPT_FILE, prompt_md, config.MAX_PROMPT_BYTES)
        ui.ok(f"PROMPT.md erstellt ({len(prompt_md)} Zeichen)")
    else:
        ui.warn("PROMPT.md konnte nicht extrahiert werden")
        print(io_utils.short(response, 500))

    if fix_plan:
        _write_state_file(config.FIX_PLAN_FILE, fix_plan, config.MAX_PLAN_BYTES)
        ui.ok(f"@fix_plan.md erstellt ({len(fix_plan)} Zeichen)")
    else:
        ui.warn("@fix_plan.md konnte nicht extrahiert werden")

    log_decision("init", user_task[:200], f"prompt_md:{len(prompt_md)}, fix_plan:{len(fix_plan)}")
    ui.info(f"Speicher: {len(events)} Events, {len(knowledge)} Knowledge-Eintraege")
    ui.remedy("Bereit. Starte mit: ralph --monitor")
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

    response = _ask_llm(
        prompts.analyze_prompt(fix_plan, completed, pending, format_events(events, 30, detailed=True)),
        "Analyse nicht ausgefuehrt.",
    )
    if not response:
        return 1
    print("\n" + "=" * 60)
    print("LLM-ANALYSE")
    print("=" * 60)
    print(response)
    log_decision("analyze", f"completed:{completed}, pending:{pending}", response[:200])
    return 0


def replan() -> int:
    print("Re-priorisiere @fix_plan.md...")
    events = load_events(100)
    current_plan = io_utils.load_file_if_exists(config.FIX_PLAN_FILE, "")

    response = _ask_llm(
        prompts.replan_prompt(current_plan, format_events(events, 30)),
        "@fix_plan.md nicht geaendert.",
    )
    if not response:
        return 1
    if not plan_utils.looks_like_plan(response):
        ui.warn("Antwort sieht nicht wie ein Task-Plan aus - @fix_plan.md bleibt unveraendert")
        print(io_utils.short(response, 500))
        return 1
    try:
        io_utils.atomic_write_text(config.FIX_PLAN_FILE, response, config.MAX_PLAN_BYTES)
    except (OSError, ValueError) as exc:
        ui.error_block("@fix_plan.md nicht schreibbar.", str(exc))
        return 1
    ui.ok("@fix_plan.md aktualisiert")
    log_decision("replan", current_plan[:200], response[:200])
    return 0


def handle_stuck(error_description: str) -> int:
    print(f"Analysiere Blocker: {io_utils.short(error_description, 100)}")
    events = load_events(50)
    current_plan = io_utils.load_file_if_exists(config.FIX_PLAN_FILE)

    response = _ask_llm(
        prompts.stuck_prompt(error_description, current_plan, format_events(events, 20, detailed=True)),
        "Keine Hilfe erstellt.",
    )
    if not response:
        return 1
    print("\n" + "=" * 60)
    print("LLM-HILFE")
    print("=" * 60)
    print(response)
    log_decision("stuck", error_description[:200], response[:200])
    return 0


def generate_summary() -> int:
    print("Erstelle Session-Zusammenfassung...")
    events = load_events(200)
    current_plan = io_utils.load_file_if_exists(config.FIX_PLAN_FILE)
    completed, pending = plan_utils.count_tasks(current_plan)

    response = _ask_llm(
        prompts.summary_prompt(completed, pending, len(events), format_events(events, 0), current_plan),
        "Keine Zusammenfassung erstellt.",
    )
    if not response:
        return 1
    print("\n" + "=" * 60)
    print("SESSION-ZUSAMMENFASSUNG")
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
