#!/usr/bin/env python3
"""Preflight checks for an orchestrator installation.

``orchestrate doctor`` answers the question a new user actually has after the
first failed command: what is missing, and what do I do about it? Every check
reports a status and, when it fails, the concrete remedy.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path
from typing import List, NamedTuple

import orchestrator_config as config
import orchestrator_ui as ui

# The provider CLI the orchestrator itself calls. The consolidator knows two
# more (qwen, kimi) and reports those in its own status output.
PRIMARY_PROVIDER_CLI = "gemini-cli"

INSTALL_HINT = "python3 provider-clis/install.py"
DOC_HINT = "docs/provider-cli.md"


class Check(NamedTuple):
    status: str
    label: str
    value: str
    remedy: str = ""


def _python_version() -> str:
    return ".".join(str(part) for part in sys.version_info[:3])


def _on_path(name: str) -> str:
    found = shutil.which(name)
    return found if found else ""


def _memory_dir_usable(directory: Path) -> bool:
    try:
        directory.mkdir(parents=True, exist_ok=True)
        probe = directory / ".doctor-probe"
        probe.write_text("", encoding="utf-8")
        probe.unlink()
    except OSError:
        return False
    return True


def collect_checks() -> List[Check]:
    checks: List[Check] = []

    checks.append(Check(ui.OK, "Python", _python_version()))

    node = _on_path(config.NODE_BIN)
    if node:
        checks.append(Check(ui.OK, "Node.js", node))
    else:
        checks.append(Check(
            ui.MISSING,
            "Node.js",
            f"'{config.NODE_BIN}' nicht gefunden (PATH)",
            "Die Provider-Wrapper werden als 'node <datei>' gestartet.",
        ))

    cli_path = config.gemini_cli_path()
    if cli_path.is_file():
        checks.append(Check(ui.OK, f"Provider-CLI ({PRIMARY_PROVIDER_CLI})", str(cli_path)))
    else:
        checks.append(Check(
            ui.MISSING,
            f"Provider-CLI ({PRIMARY_PROVIDER_CLI})",
            f"{cli_path} fehlt",
            f"installieren: {INSTALL_HINT}   (Vertrag: {DOC_HINT})",
        ))

    memory_dir = config.memory_dir()
    if _memory_dir_usable(memory_dir):
        checks.append(Check(ui.OK, "Memory-Verzeichnis", f"{memory_dir} (schreibbar)"))
    else:
        checks.append(Check(
            ui.MISSING,
            "Memory-Verzeichnis",
            f"{memory_dir} nicht anlegbar oder nicht schreibbar",
            "Pfad pruefen oder ORCHESTRATOR_MEMORY_DIR setzen.",
        ))

    claude = _on_path("claude")
    if claude:
        checks.append(Check(ui.OK, "Claude Code CLI", claude))
    else:
        checks.append(Check(
            ui.OPTIONAL,
            "Claude Code CLI",
            "'claude' nicht gefunden (PATH)",
            "Nur fuer 'ralph' noetig, nicht fuer den Orchestrator.",
        ))

    tmux = _on_path("tmux")
    if tmux:
        checks.append(Check(ui.OK, "tmux", tmux))
    else:
        checks.append(Check(
            ui.OPTIONAL,
            "tmux",
            "'tmux' nicht gefunden (PATH)",
            "Nur fuer 'ralph --monitor' noetig.",
        ))

    jq = _on_path("jq")
    if jq:
        checks.append(Check(ui.OK, "jq", jq))
    else:
        checks.append(Check(
            ui.OPTIONAL,
            "jq",
            "'jq' nicht gefunden (PATH)",
            "Optional, nur fuer das Monitor-Dashboard.",
        ))

    prompt = config.PROMPT_FILE
    plan = config.FIX_PLAN_FILE
    if prompt.is_file() or plan.is_file():
        checks.append(Check(ui.OK, "Projektdateien", f"{prompt.parent}"))
    else:
        checks.append(Check(
            ui.OPTIONAL,
            "Projektdateien",
            "keine PROMPT.md / @fix_plan.md im Projektverzeichnis",
            "Erzeugen mit: orchestrate init 'Deine Aufgabe'",
        ))

    return checks


def _first_remedy(checks: List[Check], status: str) -> str:
    for check in checks:
        if check.status == status and check.remedy:
            return check.remedy
    return ""


def run_doctor() -> int:
    checks = collect_checks()
    failed = [check for check in checks if check.status == ui.MISSING]

    print(ui.heading("Orchestrator-Diagnose"))
    print(ui.rule())
    print()

    for check in checks:
        print(f"  {ui.status_marker(check.status)} {ui.field(check.label, check.value)}")
        if check.remedy:
            print(ui.remedy(check.remedy))
    print()

    print(ui.rule())
    if failed:
        count = len(failed)
        label = "Pflichtpruefung" if count == 1 else "Pflichtpruefungen"
        print(ui.paint(f"ERGEBNIS: {count} {label} fehlgeschlagen.", ui.RED))
        remedy = _first_remedy(checks, ui.MISSING)
        if remedy:
            print(f"Naechster Schritt: {remedy}")
    else:
        print(ui.paint("ERGEBNIS: alle Pflichtpruefungen bestanden.", ui.GREEN))
    print()

    return 1 if failed else 0
