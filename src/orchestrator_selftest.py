#!/usr/bin/env python3
"""Offline self test of the orchestrator loop.

The self test starts the shipped provider stand-in exactly the way the
orchestrator starts the real provider CLI and runs the whole loop against
it: prompt building, marker extraction, validation, plan writing, task
counting and the session commands.

It needs no account, no network and no model, and it writes only into a
throwaway directory - the real home and the real project are never touched.
That makes the core of the product checkable on any machine.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path
from typing import List, Tuple

import orchestrator_config as config
import orchestrator_plan as plan_utils
import orchestrator_prompts as prompts
import orchestrator_service as service
import orchestrator_session as session
import orchestrator_ui as ui

STANDIN = Path(__file__).resolve().parent.parent / "provider-clis" / "fake-provider.js"

TASK = "Baue eine REST-API fuer Buchungen"


class Check:
    """The criteria of the self test.

    The results are collected first and printed at the end, so the criteria
    list is not mixed with the output of the run it judges.
    """

    def __init__(self) -> None:
        self.passed = 0
        self.failed = 0
        self.results: List[Tuple[str, bool]] = []

    def expect(self, label: str, condition: bool) -> None:
        self.results.append((label, bool(condition)))
        if condition:
            self.passed += 1
        else:
            self.failed += 1

    def report(self) -> int:
        print()
        print(ui.heading("Pruefung"))
        print(ui.rule())
        print()
        for label, ok in self.results:
            marker = ui.OK if ok else ui.MISSING
            print(f"  {ui.status_marker(marker)}  {label}")
        print()
        print(ui.rule())
        total = self.passed + self.failed
        if self.failed:
            print(ui.paint(f"ERGEBNIS: {self.passed} von {total} Kriterien bestanden.", ui.RED))
        else:
            print(ui.paint(f"ERGEBNIS: alle {total} Kriterien bestanden.", ui.GREEN))
        print()
        return 1 if self.failed else 0


def _install_standin(cli_dir: Path) -> Path:
    """Put the stand-in where the orchestrator expects the provider CLI."""
    cli_dir.mkdir(parents=True, exist_ok=True)
    target = cli_dir / config.GEMINI_CLI_NAME
    shutil.copyfile(STANDIN, target)
    return target


def run_selftest() -> int:
    """Run the core loop against the stand-in and report every criterion."""
    if not STANDIN.is_file():
        ui.error_block(
            "Selbsttest nicht ausfuehrbar.",
            f"Der Provider-Stand-in fehlt: {STANDIN.name}",
        )
        return 1

    check = Check()
    workdir = Path(tempfile.mkdtemp(prefix="selbst-orchestrierend-selftest."))
    previous = {key: os.environ.get(key) for key in ("ORCHESTRATOR_CLI_DIR", "ORCHESTRATOR_MEMORY_DIR")}
    previous_cwd = Path.cwd()
    try:
        cli_dir = workdir / "cli"
        memory_dir = workdir / "memory"
        project = workdir / "project"
        for directory in (cli_dir, memory_dir, project):
            directory.mkdir(parents=True, exist_ok=True)

        _install_standin(cli_dir)
        os.environ["ORCHESTRATOR_CLI_DIR"] = str(cli_dir)
        os.environ["ORCHESTRATOR_MEMORY_DIR"] = str(memory_dir)
        os.chdir(project)

        print(ui.heading("Selbsttest (offline, ohne Modell)"))
        print(ui.rule())
        print()
        ui.info(f"Arbeitsverzeichnis: {project.name}")
        ui.info("Provider: mitgelieferter Stand-in")

        code = service.init_task(TASK)
        prompt_text = (project / "PROMPT.md").read_text(encoding="utf-8") if (project / "PROMPT.md").is_file() else ""
        plan_text = (project / "@fix_plan.md").read_text(encoding="utf-8") if (project / "@fix_plan.md").is_file() else ""

        check.expect("der Befehl init liefert Exit-Code 0", code == 0)
        check.expect("PROMPT.md wurde geschrieben", bool(prompt_text))
        check.expect("@fix_plan.md wurde geschrieben", bool(plan_text))
        check.expect("die Aufgabe steht in der PROMPT.md", TASK in prompt_text)
        check.expect("der Plan traegt Prioritaeten", "(Prioritaet: HOCH)" in plan_text)
        check.expect(
            "das Plan-Vokabular ist die des Templates",
            all(f"(Prioritaet: {p})" in prompts.FIX_PLAN_TEMPLATE for p in prompts.PRIORITIES[:3]),
        )

        completed, pending = plan_utils.count_tasks(plan_text)
        check.expect(f"die Aufgabenzaehlung stimmt ({pending} offen)", pending == 5 and completed == 0)

        session.add_task("Selbsttest-Aufgabe")
        updated = (project / "@fix_plan.md").read_text(encoding="utf-8")
        check.expect("der neue Task steht in der ersten Phase", "Selbsttest-Aufgabe" in updated)
        check.expect("der neue Task traegt das Vokabular des Plans", "(Prioritaet: NEU)" in updated)

        events = memory_dir / "events.jsonl"
        check.expect("das Ereignis wurde protokolliert", events.is_file() and "orchestrate_add" in events.read_text(encoding="utf-8"))

        return check.report()
    finally:
        os.chdir(previous_cwd)
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(workdir, ignore_errors=True)
