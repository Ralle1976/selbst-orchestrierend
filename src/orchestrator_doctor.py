#!/usr/bin/env python3
"""Preflight checks for an orchestrator installation.

``orchestrate doctor`` answers the question a new user actually has after the
first failed command: what is missing, and what do I do about it? Every check
reports a status and, when it fails, the concrete remedy - including the
command that installs the missing piece.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List, NamedTuple

import orchestrator_config as config
import orchestrator_ui as ui

# The provider CLI the orchestrator itself calls. The consolidator knows two
# more (qwen, kimi) and reports those in its own status output.
PRIMARY_PROVIDER_CLI = "gemini-cli"

DOC_HINT = "docs/provider-cli.md"

# How to install the optional pieces. A hint that does not name a command
# leaves the user with the problem the doctor was supposed to solve - and a
# command of the wrong platform is no command at all.
INSTALL_COMMANDS = {
    "claude": "npm install -g @anthropic-ai/claude-code",
    "tmux": "brew install tmux   # oder: apt install tmux",
    "jq": "brew install jq   # oder: apt install jq",
}

WINDOWS_INSTALL_COMMANDS = {
    "claude": "npm install -g @anthropic-ai/claude-code",
    "tmux": "wsl --install, danach in WSL: sudo apt install tmux",
    "jq": "winget install jqlang.jq",
}


def _install_command(binary: str) -> str:
    """The command that installs ``binary`` on the platform we run on."""
    if os.name == "nt":
        return WINDOWS_INSTALL_COMMANDS[binary]
    return INSTALL_COMMANDS[binary]


class Check(NamedTuple):
    status: str
    label: str
    value: str
    remedy: str = ""
    note: str = ""


def _python_version() -> str:
    return ".".join(str(part) for part in sys.version_info[:3])


def _on_path(name: str) -> str:
    found = shutil.which(name)
    return found if found else ""


def _node_version() -> str:
    """The version of the node binary, empty when it cannot be asked."""
    try:
        completed = subprocess.run(
            [config.NODE_BIN, "--version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""
    return completed.stdout.strip()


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
        checks.append(Check(ui.OK, "Node.js", _node_version() or ui.display_path(node)))
    else:
        checks.append(Check(
            ui.MISSING,
            "Node.js",
            f"'{config.NODE_BIN}' nicht gefunden (PATH)",
            "https://nodejs.org - danach 'node --version' pruefen",
        ))

    cli_path = config.gemini_cli_path()
    if cli_path.is_file():
        checks.append(Check(ui.OK, f"Provider-CLI ({PRIMARY_PROVIDER_CLI})", ui.display_path(cli_path)))
    else:
        checks.append(Check(
            ui.MISSING,
            f"Provider-CLI ({PRIMARY_PROVIDER_CLI})",
            f"{ui.display_path(cli_path)} fehlt",
            f"{config.PYTHON_COMMAND} provider-clis/install.py",
            f"Vertrag: {DOC_HINT}",
        ))

    for name in ("qwen", "kimi"):
        path = config.cli_dir() / f"{name}-cli"
        if path.is_file():
            checks.append(Check(ui.OK, f"Provider-CLI ({name}-cli)", ui.display_path(path)))
        else:
            checks.append(Check(
                ui.OPTIONAL,
                f"Provider-CLI ({name}-cli)",
                f"{ui.display_path(path)} fehlt",
                f"installieren: {config.PYTHON_COMMAND} provider-clis/install.py",
                "Nur fuer den Multi-Provider-Konsolidator noetig.",
            ))

    memory_dir = config.memory_dir()
    if _memory_dir_usable(memory_dir):
        checks.append(Check(ui.OK, "Memory-Verzeichnis", f"{ui.display_path(memory_dir)} (schreibbar)"))
    else:
        checks.append(Check(
            ui.MISSING,
            "Memory-Verzeichnis",
            f"{ui.display_path(memory_dir)} nicht anlegbar oder nicht schreibbar",
            "Pfad pruefen oder ORCHESTRATOR_MEMORY_DIR setzen.",
        ))

    for binary, label, why in (
        ("claude", "Claude Code CLI", "Nur fuer 'ralph' noetig, nicht fuer den Orchestrator."),
        ("tmux", "tmux", "Nur fuer 'ralph --monitor' noetig."),
        ("jq", "jq", "Optional, nur fuer das Monitor-Dashboard."),
    ):
        found = _on_path(binary)
        if found:
            checks.append(Check(ui.OK, label, ui.display_path(found)))
        else:
            checks.append(Check(
                ui.OPTIONAL,
                label,
                f"'{binary}' nicht gefunden (PATH)",
                f"installieren: {_install_command(binary)}",
                why,
            ))

    prompt = config.PROMPT_FILE
    plan = config.FIX_PLAN_FILE
    if prompt.is_file() or plan.is_file():
        checks.append(Check(ui.OK, "Projektdateien", f"{ui.display_path(prompt.parent)}"))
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

    # The verdict comes first: a user who scans only the first lines has to
    # see what is broken and what to do about it.
    if failed:
        count = len(failed)
        label = "Pflichtpruefung" if count == 1 else "Pflichtpruefungen"
        optional = [c for c in checks if c.status == ui.OPTIONAL]
        note = ""
        if optional:
            note = f", {len(optional)} optionale Teile fehlen"
        print(ui.paint(f"ERGEBNIS: {count} {label} fehlgeschlagen{note}.", ui.RED))
        remedy = _first_remedy(checks, ui.MISSING)
        if remedy:
            ui.remedy(f"Naechster Schritt: {remedy}")
    else:
        print(ui.paint("ERGEBNIS: alle Pflichtpruefungen bestanden.", ui.GREEN))
    print()

    for check in checks:
        print(f"  {ui.status_marker(check.status)}  {ui.field(check.label, check.value)}")
        if check.remedy:
            ui.remedy(check.remedy)
        if check.note:
            ui.remedy(check.note)
    print()

    return 1 if failed else 0
