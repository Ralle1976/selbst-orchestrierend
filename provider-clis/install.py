#!/usr/bin/env python3
"""Install the provider CLI wrappers the orchestrator calls.

The orchestrator executes ``node <ORCHESTRATOR_CLI_DIR>/<provider>-cli`` with a
JSON request on stdin (see docs/provider-cli.md). This script installs one
wrapper file under the three provider names, so a fresh checkout becomes
usable without hand-writing a script.

Usage:
    python3 provider-clis/install.py [--dir DIR] [--force]

    --dir DIR   Target directory (default: $ORCHESTRATOR_CLI_DIR or
                ~/.claude/commands)
    --force     Overwrite wrappers that already exist
"""

from __future__ import annotations

import argparse
import os
import shutil
import stat
import sys
from pathlib import Path

PROVIDER_NAMES = ("gemini", "qwen", "kimi")
SOURCE = Path(__file__).resolve().parent / "provider-cli.js"


def target_dir(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit).expanduser()
    env = os.getenv("ORCHESTRATOR_CLI_DIR", "").strip()
    if env:
        return Path(env).expanduser()
    return Path.home() / ".claude" / "commands"


def install(target: Path, force: bool) -> int:
    if not SOURCE.is_file():
        print(f"ERROR: wrapper source not found: {SOURCE}", file=sys.stderr)
        return 1

    target.mkdir(parents=True, exist_ok=True)
    installed: list[str] = []
    skipped: list[str] = []

    for provider in PROVIDER_NAMES:
        destination = target / f"{provider}-cli"
        if destination.exists() and not force:
            skipped.append(destination.name)
            continue
        shutil.copyfile(SOURCE, destination)
        # The wrapper is launched as "node <file>", but an executable bit makes
        # it usable as a plain command as well.
        mode = destination.stat().st_mode
        destination.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        installed.append(destination.name)

    if installed:
        print(f"Provider-Wrapper installiert nach {target}:")
        for name in installed:
            print(f"  + {name}")
    if skipped:
        print(f"uebersprungen (existiert bereits, --force zum Ersetzen): {', '.join(skipped)}")

    if not installed and skipped:
        print("Nichts zu tun. Mit --force neu installieren.")
        return 0

    print()
    print("Naechster Schritt: 'orchestrate doctor' prueft die Einrichtung.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dir", help="Zielverzeichnis fuer die Wrapper")
    parser.add_argument("--force", action="store_true", help="vorhandene Wrapper ersetzen")
    args = parser.parse_args(argv)
    return install(target_dir(args.dir), args.force)


if __name__ == "__main__":
    raise SystemExit(main())
