#!/usr/bin/env python3
"""Provider registry, provider status and the fallback chain.

The orchestrator does not talk to a provider API. It starts a small wrapper
per provider and reads one JSON line back. This module knows which providers
exist, which one may be used right now, and how a failed provider is recorded.
"""

from __future__ import annotations

import os
import sys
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
        # The context window of the model that is requested. The wrapper asks
        # the user's own provider CLI for this model; the number below is what
        # that model can take, not what the orchestrator actually sends.
        "context": 1_000_000,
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


def _status_file() -> Path:
    return config.memory_dir() / "provider_status.json"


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
        return False, f"Unbekannter Provider: {name}"
    provider = PROVIDERS[name]
    entry = get_provider_status()["providers"][name]

    if not cli_path(name).is_file():
        return False, "Provider-CLI fehlt"

    calls_today = entry.get("calls_today", 0)
    try:
        calls_today = int(calls_today)
    except (TypeError, ValueError):
        calls_today = 0
    if calls_today >= provider["daily_limit"]:
        return False, f"Tagesbudget erreicht ({provider['daily_limit']})"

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
                return False, f"Abklingzeit nach {errors} Fehlern"

    return True, "bereit"


def select_provider() -> Tuple[Optional[str], str]:
    """Pick the highest priority usable provider."""
    for name, _provider in sorted(PROVIDERS.items(), key=lambda item: item[1]["priority"]):
        can_use, reason = can_use_provider(name)
        if can_use:
            return name, f"{name} gewaehlt: {reason}"
    return None, "Kein Provider verfuegbar"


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


