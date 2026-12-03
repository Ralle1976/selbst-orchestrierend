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

import os
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, Optional, Tuple

import orchestrator_cli_client as llm
import orchestrator_config as config
import orchestrator_io as io_utils

GEMINI_TIER = config.GEMINI_TIER


def _cli_dir() -> Path:
    return Path(os.getenv("ORCHESTRATOR_CLI_DIR", str(config.CLI_DIR))).expanduser()


PROVIDERS: Dict[str, Dict] = {
    "gemini": {
        "cli_name": "gemini-cli",
        "model": "gemini-2.0-flash" if GEMINI_TIER == "pro" else "gemini-3.0-flash",
        "context": 2_000_000 if GEMINI_TIER == "pro" else 1_000_000,
        "daily_limit": 10000 if GEMINI_TIER == "pro" else 60,
        "cooldown_hours": 0.1 if GEMINI_TIER == "pro" else 1,
        "priority": 1,
        "payload": {"yolo": True},
    },
    "qwen": {
        "cli_name": "qwen-cli",
        "model": "qwen3-turbo",
        "context": 32_000,
        "daily_limit": 500,
        "cooldown_hours": 0.25,
        "priority": 2,
        "payload": {"approval_mode": "yolo"},
    },
    "kimi": {
        "cli_name": "kimi-cli",
        "model": "kimi-k2-0711",
        "context": 256_000,
        "daily_limit": 100,
        "cooldown_hours": 0.5,
        "priority": 3,
        "payload": {"approval_mode": "yolo"},
    },
}


def _memory_dir() -> Path:
    return config.memory_dir()


def _events_file() -> Path:
    return _memory_dir() / "events.jsonl"


def _summaries_file() -> Path:
    return _memory_dir() / "summaries.json"


def _status_file() -> Path:
    return _memory_dir() / "provider_status.json"


def _flag_file() -> Path:
    return _memory_dir() / ".needs_consolidation"


def cli_path(name: str) -> Path:
    return _cli_dir() / PROVIDERS[name]["cli_name"]


def _fresh_provider_state() -> Dict:
    return {
        "calls_today": 0,
        "last_call": None,
        "last_error": None,
        "consecutive_errors": 0,
        "date": datetime.now().strftime("%Y-%m-%d"),
    }


def get_provider_status() -> Dict:
    """Load provider status, backfilling providers added after the file was written."""
    status = io_utils.load_json(_status_file(), {})
    if not isinstance(status, dict):
        status = {}
    providers = status.get("providers")
    if not isinstance(providers, dict):
        providers = {}
    today = datetime.now().strftime("%Y-%m-%d")

    for name in PROVIDERS:
        entry = providers.get(name)
        if not isinstance(entry, dict):
            entry = _fresh_provider_state()
        for key, value in _fresh_provider_state().items():
            entry.setdefault(key, value)
        if entry.get("date") != today:
            entry["calls_today"] = 0
            entry["date"] = today
            entry["consecutive_errors"] = 0
        providers[name] = entry

    status["providers"] = providers
    return status


def update_provider_status(name: str, success: bool, error: Optional[str] = None) -> None:
    """Update provider status after a call (error text is redacted)."""
    status = get_provider_status()
    entry = status["providers"][name]

    entry["calls_today"] = int(entry.get("calls_today", 0)) + 1
    entry["last_call"] = datetime.now().isoformat()
    if success:
        entry["consecutive_errors"] = 0
        entry["last_error"] = None
    else:
        entry["consecutive_errors"] = int(entry.get("consecutive_errors", 0)) + 1
        entry["last_error"] = io_utils.short(error, 200)

    try:
        io_utils.save_json(_status_file(), status)
    except (OSError, ValueError) as exc:
        print(f"WARN: provider status not saved: {exc}", file=sys.stderr)


def _parse_timestamp(raw) -> Optional[datetime]:
    if not raw or not isinstance(raw, str):
        return None
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        return None


def can_use_provider(name: str) -> Tuple[bool, str]:
    """Check whether a provider may be called right now."""
    if name not in PROVIDERS:
        return False, f"Unknown provider: {name}"
    provider = PROVIDERS[name]
    entry = get_provider_status()["providers"][name]

    if not cli_path(name).is_file():
        return False, f"CLI not found: {cli_path(name)}"

    calls_today = entry.get("calls_today", 0)
    try:
        calls_today = int(calls_today)
    except (TypeError, ValueError):
        calls_today = 0
    if calls_today >= provider["daily_limit"]:
        return False, f"Daily limit reached ({provider['daily_limit']})"

    errors = entry.get("consecutive_errors", 0)
    try:
        errors = int(errors)
    except (TypeError, ValueError):
        errors = 0
    if errors >= 3:
        last_call = _parse_timestamp(entry.get("last_call"))
        if last_call:
            cooldown = timedelta(hours=provider["cooldown_hours"] * errors)
            if datetime.now() < last_call + cooldown:
                return False, f"In cooldown (consecutive errors: {errors})"

    return True, "OK"


def select_provider() -> Tuple[Optional[str], str]:
    """Pick the highest priority usable provider."""
    for name, _provider in sorted(PROVIDERS.items(), key=lambda item: item[1]["priority"]):
        can_use, reason = can_use_provider(name)
        if can_use:
            return name, f"Selected {name}: {reason}"
    return None, "No providers available"


def call_provider(name: str, prompt: str) -> Optional[str]:
    """Call one provider through the bounded CLI wrapper."""
    if name not in PROVIDERS:
        return None
    provider = PROVIDERS[name]
    payload = {"prompt": prompt, "model": provider["model"]}
    payload.update(provider.get("payload", {}))

    ok, stdout, error = llm.run_cli(
        cli_path(name), payload, timeout=config.CONSOLIDATOR_TIMEOUT_SECONDS
    )
    if not ok:
        update_provider_status(name, False, error or "call failed")
        return None

    answer = llm.parse_cli_response(stdout)
    if not answer:
        update_provider_status(name, False, "unparsable CLI response")
        return None
    update_provider_status(name, True)
    return answer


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
        return False, "No consolidation needed"
    if not _events_file().exists():
        return False, "No events file"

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
        return False, "No new events"

    events_text = "\n".join(
        f"[{io_utils.short(e.get('timestamp', ''), 40)}] {io_utils.short(e, 400)}"
        for e in new_events[-50:]
        if isinstance(e, dict)
    )
    previous_summary = summaries.get("latest_summary") or "Keine vorherige Zusammenfassung."
    prompt = _consolidation_prompt(previous_summary, events_text, len(new_events))

    provider_name, selection_msg = select_provider()
    if provider_name:
        print(f"Using provider: {provider_name}")
        summary = call_provider(provider_name, prompt)
        if summary:
            _store_summary(summaries, summary, provider_name, len(all_events), len(new_events))
            return True, f"Consolidated with {provider_name}"
    else:
        print(f"No primary provider: {io_utils.short(selection_msg, 120)}")

    for fallback_name in ["qwen", "kimi", "gemini"]:
        if fallback_name == provider_name:
            continue
        can_use, _reason = can_use_provider(fallback_name)
        if not can_use:
            continue
        print(f"Trying fallback: {fallback_name}")
        summary = call_provider(fallback_name, prompt)
        if summary:
            _store_summary(summaries, summary, fallback_name, len(all_events), len(new_events))
            return True, f"Consolidated with fallback {fallback_name}"

    return False, "All providers failed"


def show_status() -> None:
    """Print multi-provider status."""
    print("Multi-Provider Consolidator Status")
    print("=" * 50)
    for name, provider in PROVIDERS.items():
        entry = get_provider_status()["providers"][name]
        can_use, reason = can_use_provider(name)
        print(f"\n{name.upper()} (priority: {provider['priority']})")
        print(f"  CLI: {'OK' if cli_path(name).is_file() else 'MISSING'}")
        print(f"  Model: {provider['model']}")
        print(f"  Context: {provider['context']:,} tokens")
        print(f"  Calls today: {entry.get('calls_today', 0)}/{provider['daily_limit']}")
        print(f"  Last call: {entry.get('last_call') or 'Never'}")
        print(f"  Errors: {entry.get('consecutive_errors', 0)}")
        print(f"  Available: {'YES' if can_use else f'NO - {reason}'}")

    summaries = io_utils.load_json(_summaries_file(), {})
    if not isinstance(summaries, dict):
        summaries = {}
    print("\n" + "=" * 50)
    print(f"Last consolidation: {summaries.get('last_consolidated', 'Never')}")
    print(f"Last provider used: {summaries.get('last_provider', 'None')}")
    print(f"Events processed: {summaries.get('last_event_count', 0)}")


def daemon_mode(max_iterations: int = 0, sleep_fn=time.sleep) -> int:
    """Run until stopped. `max_iterations` > 0 bounds the loop (used by tests)."""
    print("Starting Multi-Provider Consolidator Daemon...")
    print(f"Check interval: {config.CONSOLIDATOR_INTERVAL_SECONDS} seconds")
    iterations = 0
    while True:
        if max_iterations and iterations >= max_iterations:
            print("Max iterations reached - daemon stopped.")
            break
        iterations += 1
        try:
            if _flag_file().exists():
                print(f"\n[{datetime.now().isoformat()}] Consolidation triggered")
                success, message = consolidate_with_fallback()
                print(f"Result: {message}")
            else:
                print(".", end="", flush=True)
        except (OSError, ValueError) as exc:
            print(f"\nError: {exc}", file=sys.stderr)
        sleep_fn(config.CONSOLIDATOR_INTERVAL_SECONDS)
    return iterations


# Outcomes that mean "nothing to do" rather than "consolidation failed".
NO_OP_OUTCOMES = ("No consolidation needed", "No events file", "No new events")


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
