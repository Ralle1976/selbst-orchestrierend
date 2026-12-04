"""One-off: the findings of the second critic round.

- the error block gets the shared marker, and its steps are marked as
  remedies, so they look like the remedies in the doctor
- the doctor names the installer of the platform it runs on
- one column width and one indent in the provider status
- the provider status offers a remedy when nothing is usable
- one capitalisation and one state explanation in the circuit breaker
- `orchestrate add` produces the same structure the template shows
- the plan heading matches the encoding of the rest of the CLI
"""
import pathlib


def patch(path, pairs):
    p = pathlib.Path(path)
    t = p.read_text(encoding="utf-8")
    missing = [a for a, _ in pairs if a not in t]
    if missing:
        raise SystemExit(f"{path}: NOT FOUND:\n" + "\n".join(missing))
    for a, b in pairs:
        t = t.replace(a, b)
    p.write_text(t, encoding="utf-8")
    print("patched", path)


# --- the error block uses the shared marker and marks its remedies -------
patch("src/orchestrator_ui.py", [
    ('''    sys.stdout.flush()
    print(f"{paint('FEHLER', RED, sys.stderr)}: {consequence}", file=sys.stderr)
    if cause:
        print(f"  {'Ursache':<{STEP_WIDTH}}: {cause}", file=sys.stderr)
    for label, value in steps:
        print(f"  {label:<{STEP_WIDTH}}: {value}", file=sys.stderr)''',
     '''    sys.stdout.flush()
    marker = status_marker(MISSING)
    print(f"  {marker}  {consequence}", file=sys.stderr)
    if cause:
        print(f"  {'Ursache':<{STEP_WIDTH}}: {cause}", file=sys.stderr)
    for label, value in steps:
        step = f"  {label:<{STEP_WIDTH}}: {value}"
        print(f"  -> {paint(step, CYAN, sys.stderr)}", file=sys.stderr)'''),
])

# --- the steps of a provider failure are guidance, not labels ------------
patch("src/orchestrator_cli_client.py", [
    ('''            ("erwartet", ui.display_path(cli_path)),
            ("Behebung", f"{config.PYTHON_COMMAND} provider-clis/install.py"),
            ("Vertrag", "docs/provider-cli.md"),
            ("Diagnose", "orchestrate doctor"),''',
     '''            ("Pfad", ui.display_path(cli_path)),
            ("Befehl", f"{config.PYTHON_COMMAND} provider-clis/install.py"),
            ("Doku", "docs/provider-cli.md"),
            ("Pruefen", "orchestrate doctor"),'''),
])

# --- the doctor names the installer of the running platform --------------
patch("src/orchestrator_doctor.py", [
    ('''# How to install the optional pieces. A hint that does not name a command
# leaves the user with the problem the doctor was supposed to solve.
INSTALL_COMMANDS = {
    "claude": "npm install -g @anthropic-ai/claude-code",
    "tmux": "brew install tmux   # oder: apt install tmux",
    "jq": "brew install jq   # oder: apt install jq",
}''',
     '''# How to install the optional pieces. A hint that does not name a command
# leaves the user with the problem the doctor was supposed to solve - and a
# command of the wrong platform is no command at all.
INSTALL_COMMANDS = {
    "claude": "npm install -g @anthropic-ai/claude-code",
    "tmux": "brew install tmux   # oder: apt install tmux",
    "jq": "brew install jq   # oder: apt install jq",
}

WINDOWS_INSTALL_COMMANDS = {
    "claude": "npm install -g @anthropic-ai/claude-code",
    "tmux": "wsl --install   # tmux laeuft unter WSL",
    "jq": "winget install jqlang.jq",
}


def _install_command(binary: str) -> str:
    """The command that installs ``binary`` on the platform we run on."""
    if os.name == "nt":
        return WINDOWS_INSTALL_COMMANDS[binary]
    return INSTALL_COMMANDS[binary]'''),
    ("import shutil\nimport sys", "import os\nimport shutil\nimport sys"),
    ('f"installieren: {INSTALL_COMMANDS[binary]}",', 'f"installieren: {_install_command(binary)}"),'),
    ('''            print(f"Naechster Schritt: {remedy}")
    else:
        print(ui.paint("ERGEBNIS: alle Pflichtpruefungen bestanden.", ui.GREEN))
    print(ui.rule())
    print()''',
     '''            print(f"Naechster Schritt: {remedy}")
    else:
        print(ui.paint("ERGEBNIS: alle Pflichtpruefungen bestanden.", ui.GREEN))
    print()'''),
])

# --- one column width, one indent, one remedy in the provider status ----
patch("src/multi_provider_consolidator.py", [
    ("ui.field('Verfuegbar', 'ja' if can_use else f'nein - {reason}', 22)",
     "ui.field('Verfuegbar', 'ja' if can_use else f'nein - {reason}', 28)"),
    ('print(f"           {ui.field(label, value, 22)}")',
     'print(f"             {ui.field(label, value, 28)}")'),
    ('print(ui.field("Letzte Konsolidierung", summaries.get("last_consolidated") or "nie"))',
     'print(ui.field("Letzte Konsolidierung", summaries.get("last_consolidated") or "nie", 28))'),
    ('print(ui.field("Zuletzt genutzter Provider", summaries.get("last_provider") or "keiner"))',
     'print(ui.field("Zuletzt genutzter Provider", summaries.get("last_provider") or "keiner", 28))'),
    ('print(ui.field("Verarbeitete Events", summaries.get("last_event_count", 0)))',
     'print(ui.field("Verarbeitete Events", summaries.get("last_event_count", 0), 28))'),
    ('("Kontextfenster", f"{provider[\'context\']:,} Token".replace(",", ".")),',
     '("Kontextfenster (Modell)", f"{provider[\'context\']:,} Token".replace(",", ".")),'),
])

# --- `orchestrate add` produces the structure the template shows ----------
patch("src/orchestrator_plan.py", [
    ('"\\n\\n## Zusaetzliche Aufgaben\\n"', '"\\n\\n## Phase 1: Aufgaben\\n"'),
])

patch("src/orchestrator_session.py", [
    ('ui.remedy("Ein Task wird mit \'orchestrate add\' in die erste Phase eingehaengt.")',
     'ui.remedy("\'orchestrate add\' haengt einen Task an die erste Phase an.")'),
])

# --- adding a task to a fresh project is not a warning ------------------
patch("src/orchestrator_session.py", [
    ('ui.warn(f"{plan_path} existiert nicht - lege neuen Plan an")',
     'ui.info(f"{plan_path} existiert nicht - lege neuen Plan an")'),
])

# --- one language and one capitalisation in the shell --------------------
patch("ralph-system/ralph_loop.sh", [
    ("Usage: ralph [OPTIONS]", "Verwendung: ralph [OPTIONS]"),
])

patch("ralph-system/lib/circuit_breaker.sh", [
    ('cb_row "kein Fortschritt"', 'cb_row "Kein Fortschritt"'),
    ('''    if [[ -f "$CIRCUIT_BREAKER_HISTORY_FILE" ]]; then
        cb_row "Verlauf" "$(wc -l < "$CIRCUIT_BREAKER_HISTORY_FILE") Eintraege"
    fi''',
     '''    if [[ -f "$CIRCUIT_BREAKER_HISTORY_FILE" ]]; then
        cb_row "Verlauf" "$(wc -l < "$CIRCUIT_BREAKER_HISTORY_FILE") Eintraege"
    fi
    if [[ "$state" == "OPEN" ]]; then
        printf "  -> %sDer Loop ist angehalten: es gab %s Durchlaeufe ohne Fortschritt.%s\\n" \\
            "$CB_CYAN" "$loops" "$CB_NC"
    else
        printf "  -> %sNormalzustand: der Loop darf weiterlaufen.%s\\n" "$CB_CYAN" "$CB_NC"
    fi'''),
])
