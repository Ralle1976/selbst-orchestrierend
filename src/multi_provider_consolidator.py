#!/usr/bin/env python3
"""Multi-provider consolidation daemon.

Gemini is primary, Qwen the fallback, Kimi the emergency fallback. Every call
goes through the bounded CLI wrapper, errors are redacted before they are
persisted, and state files are written atomically.

Usage:
    python3 multi_provider_consolidator.py run       # Run once
    python3 multi_provider_consolidator.py daemon    # Run as daemon
    python3 multi_provider_consolidator.py force     # Force with any available provider
    python3 multi_provider_consolidator.py status    # Show provider status
"""

import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, Tuple

import orchestrator_cli_client as llm
import orchestrator_config as config
import orchestrator_io as io_utils
import orchestrator_ui as ui
from orchestrator_providers import (
    PROVIDERS,
    call_provider,
    can_use_provider,
    cli_path,
    get_provider_status,
    select_provider,
    update_provider_status,  # noqa: F401 - Teil der oeffentlichen API
)


def _memory_dir() -> Path:
    return config.memory_dir()


def _events_file() -> Path:
    return _memory_dir() / "events.jsonl"


def _summaries_file() -> Path:
    return _memory_dir() / "summaries.json"


def _flag_file() -> Path:
    return _memory_dir() / ".needs_consolidation"


def _consolidation_prompt(previous_summary: str, events_text: str, event_count: int) -> str:
    return f"""Du bist ein Memory-Konsolidator fuer ein Multi-Agent-System.

VORHERIGE ZUSAMMENFASSUNG:
{previous_summary}

NEUE EVENTS ({event_count} Stueck):
{events_text}

AUFGABE:
1. Fasse die neuen Events kurz zusammen (max 150 Woerter)
2. Identifiziere wichtige Erkenntnisse/Entscheidungen
3. Notiere offene Aufgaben

FORMAT:
## Session Update
[Kurze Zusammenfassung]

## Erkenntnisse
- [Punkt 1]

## Offene Aufgaben
- [ ] [Aufgabe 1]
"""


def _store_summary(summaries: Dict, summary: str, provider_name: str, total_events: int, processed: int) -> None:
    summaries["latest_summary"] = summary
    summaries["last_consolidated"] = datetime.now().isoformat()
    summaries["last_event_count"] = total_events
    summaries["last_provider"] = provider_name

    history = summaries.get("consolidations")
    if not isinstance(history, list):
        history = []
    history.append({
        "timestamp": datetime.now().isoformat(),
        "events_processed": processed,
        "total_events": total_events,
        "provider": provider_name,
    })
    summaries["consolidations"] = history[-100:]

    io_utils.save_json(_summaries_file(), summaries)
    _flag_file().unlink(missing_ok=True)


def consolidate_with_fallback() -> Tuple[bool, str]:
    """Consolidate with the best available provider, then fall back."""
    _memory_dir().mkdir(parents=True, exist_ok=True)

    if not _flag_file().exists():
        return False, "Nichts zu konsolidieren"
    if not _events_file().exists():
        return False, "Keine Events-Datei"

    summaries = io_utils.load_json(_summaries_file(), {"last_event_count": 0})
    if not isinstance(summaries, dict):
        summaries = {"last_event_count": 0}

    all_events = io_utils.load_jsonl(_events_file())
    try:
        last_count = int(summaries.get("last_event_count", 0))
    except (TypeError, ValueError):
        last_count = 0
    last_count = max(0, min(last_count, len(all_events)))
    new_events = all_events[last_count:]

    if not new_events:
        _flag_file().unlink(missing_ok=True)
        return False, "Keine neuen Events"

    events_text = "\n".join(
        f"[{io_utils.short(e.get('timestamp', ''), 40)}] {io_utils.short(e, 400)}"
        for e in new_events[-50:]
        if isinstance(e, dict)
    )
    previous_summary = summaries.get("latest_summary") or "Keine vorherige Zusammenfassung."
    prompt = _consolidation_prompt(previous_summary, events_text, len(new_events))

    provider_name, selection_msg = select_provider()
    if provider_name:
        print(f"  -> Provider: {provider_name}")
        summary = call_provider(provider_name, prompt)
        if summary:
            _store_summary(summaries, summary, provider_name, len(all_events), len(new_events))
            return True, f"Konsolidiert mit {provider_name}"
    else:
        print(f"  -> Kein Provider verfuegbar: {io_utils.short(selection_msg, 120)}")

    for fallback_name in ["qwen", "kimi", "gemini"]:
        if fallback_name == provider_name:
            continue
        can_use, _reason = can_use_provider(fallback_name)
        if not can_use:
            continue
        print(f"  -> Fallback: {fallback_name}")
        summary = call_provider(fallback_name, prompt)
        if summary:
            _store_summary(summaries, summary, fallback_name, len(all_events), len(new_events))
            return True, f"Konsolidiert mit Fallback {fallback_name}"

    return False, "Alle Provider fehlgeschlagen"


def show_status() -> None:
    """Print the provider status in the shared status format."""
    print(ui.heading("Multi-Provider-Status"))
    print(ui.rule())
    print()

    status = get_provider_status()["providers"]
    usable = 0
    for name, provider in PROVIDERS.items():
        entry = status[name]
        can_use, reason = can_use_provider(name)
        usable += 1 if can_use else 0
        marker = ui.OK if can_use else ui.MISSING
        print(f"  {name.upper()}  (Reihenfolge {provider['priority']})")
        print(f"    {ui.status_marker(marker)}  "
              f"{ui.field('Verfuegbar', 'ja' if can_use else f'nein - {reason}', 30)}")
        rows = [
            ("Provider-CLI", ui.display_path(cli_path(name))),
            ("Modell (angefragt)", provider["model"]),
            ("Kontextfenster (Modell)", f"{provider['context']:,} Token".replace(",", ".")),
            ("Aufrufe heute", f"{entry.get('calls_today', 0)} / {provider['daily_limit']} (eigene Grenze)"),
        ]
        # Only the diagnostics that carry information. A "nie" or a zero is
        # noise in a status view.
        if entry.get("last_call"):
            rows.append(("Letzter Aufruf", entry["last_call"]))
        if entry.get("consecutive_errors"):
            rows.append(("Fehler in Folge", entry["consecutive_errors"]))
        for label, value in rows:
            print(f"             {ui.field(label, value, 30)}")
        print()

    summaries = io_utils.load_json(_summaries_file(), {})
    if not isinstance(summaries, dict):
        summaries = {}
    print(ui.rule())
    print(ui.field("Letzte Konsolidierung", summaries.get("last_consolidated") or "nie", 30))
    print(ui.field("Zuletzt genutzter Provider", summaries.get("last_provider") or "keiner", 30))
    print(ui.field("Verarbeitete Events", summaries.get("last_event_count", 0), 30))
    if not usable:
        # A status view that lists broken things without saying what to do
        # about them leaves the user where it found them.
        ui.remedy(f"installieren: {config.PYTHON_COMMAND} provider-clis/install.py")
    print()


def daemon_mode(max_iterations: int = 0, sleep_fn=time.sleep) -> int:
    """Run until stopped. `max_iterations` > 0 bounds the loop (used by tests)."""
    print("Multi-Provider-Daemon gestartet...")
    print(f"Pruefintervall: {config.CONSOLIDATOR_INTERVAL_SECONDS} Sekunden")
    iterations = 0
    while True:
        if max_iterations and iterations >= max_iterations:
            print("Maximale Iteration erreicht - Daemon gestoppt.")
            break
        iterations += 1
        try:
            if _flag_file().exists():
                print(f"\n[{datetime.now().isoformat()}] Konsolidierung ausgeloest")
                success, message = consolidate_with_fallback()
                print(f"Ergebnis: {message}")
            else:
                print(".", end="", flush=True)
        except (OSError, ValueError) as exc:
            ui.error_block("Konsolidierung fehlgeschlagen.", str(exc))
        sleep_fn(config.CONSOLIDATOR_INTERVAL_SECONDS)
    return iterations


# Outcomes that mean "nothing to do" rather than "consolidation failed".
NO_OP_OUTCOMES = ("Nichts zu konsolidieren", "Keine Events-Datei", "Keine neuen Events")


def exit_code_for(success: bool, message: str) -> int:
    """Map a consolidation outcome to a process exit code.

    Having nothing to consolidate is not a failure, but a missing or failing
    provider is: cron jobs and CI steps must notice a broken consolidation
    instead of silently reporting success.
    """
    if success or message in NO_OP_OUTCOMES:
        return 0
    return 1


def main(argv=None) -> int:
    args = list(sys.argv if argv is None else argv)
    if len(args) < 2:
        print(__doc__)
        return 1

    cmd = args[1]
    if cmd == "run":
        success, message = consolidate_with_fallback()
        print(message)
        return exit_code_for(success, message)
    elif cmd == "force":
        _memory_dir().mkdir(parents=True, exist_ok=True)
        _flag_file().touch()
        success, message = consolidate_with_fallback()
        print(message)
        return exit_code_for(success, message)
    elif cmd == "daemon":
        daemon_mode()
    elif cmd == "status":
        show_status()
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    llm.ensure_utf8_stdio()
    raise SystemExit(main())
