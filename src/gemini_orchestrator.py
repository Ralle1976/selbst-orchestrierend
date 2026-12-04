#!/usr/bin/env python3
"""Gemini Orchestrator - strategic brain of the multi-agent system.

Thin CLI front end. The logic lives in the ``orchestrator_*`` modules so every
use case can be unit tested without an LLM, a network or a real home directory.

Usage:
    python3 gemini_orchestrator.py init "task"      # New task -> PROMPT.md + @fix_plan.md
    python3 gemini_orchestrator.py add "task"       # Add a task to the running session
    python3 gemini_orchestrator.py analyze          # Analyse the current situation
    python3 gemini_orchestrator.py replan           # Re-prioritise @fix_plan.md
    python3 gemini_orchestrator.py stuck "error"    # Help with a blocker
    python3 gemini_orchestrator.py summary          # Summarise the session
    python3 gemini_orchestrator.py next             # Suggest the next action
    python3 gemini_orchestrator.py watch            # Watch daemon for stalled loops
    python3 gemini_orchestrator.py watch --stop     # Stop the watch daemon
    python3 gemini_orchestrator.py hint             # Show the current hint
    python3 gemini_orchestrator.py template         # Show the plan format
    python3 gemini_orchestrator.py selftest         # Run the core loop offline
    python3 gemini_orchestrator.py doctor           # Check the installation
"""

import sys

import orchestrator_cli_client as llm
import orchestrator_daemon as daemon
import orchestrator_doctor as doctor
import orchestrator_selftest as selftest
import orchestrator_service as service
import orchestrator_session as session
import orchestrator_watch as watch


def _require_argument(argv, usage: str) -> str:
    if len(argv) < 3 or not argv[2].strip():
        print(f"ERROR: {usage}", file=sys.stderr)
        raise SystemExit(2)
    return " ".join(argv[2:])


def main(argv=None) -> int:
    llm.ensure_utf8_stdio()
    args = list(sys.argv if argv is None else argv)

    if len(args) < 2 or args[1] in {"-h", "--help", "help"}:
        print(__doc__)
        return 0 if len(args) >= 2 else 1

    command = args[1]

    if command == "init":
        return service.init_task(_require_argument(args, 'init benoetigt eine Aufgabe: init "..."'))
    if command == "add":
        return session.add_task(_require_argument(args, 'add benoetigt eine Aufgabe: add "..."'))
    if command == "analyze":
        return service.analyze_situation()
    if command == "replan":
        return service.replan()
    if command == "stuck":
        return service.handle_stuck(_require_argument(args, 'stuck benoetigt eine Beschreibung: stuck "..."'))
    if command == "summary":
        return service.generate_summary()
    if command == "next":
        return session.suggest_next()
    if command == "hint":
        return session.show_hint()
    if command == "template":
        return session.show_template()
    if command == "selftest":
        return selftest.run_selftest()
    if command == "doctor":
        return doctor.run_doctor()
    if command == "watch":
        if len(args) >= 3 and args[2] == "--stop":
            return daemon.stop_daemon()
        if len(args) >= 3 and args[2] == "--status":
            return daemon.watch_status()
        watch.run_watch_daemon()
        return 0

    print(f"Unbekannter Befehl: {command}\n", file=sys.stderr)
    print(__doc__)
    return 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\nAbgebrochen.")
        raise SystemExit(130)
