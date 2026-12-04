"""Tests for the multi-provider consolidator (all providers mocked, offline)."""

import json
from datetime import datetime, timedelta

import pytest

import multi_provider_consolidator as mpc
import orchestrator_config as config


@pytest.fixture
def provider_cli(isolated_env):
    for name in mpc.PROVIDERS:
        (isolated_env["cli_dir"] / mpc.PROVIDERS[name]["cli_name"]).write_text("#!/usr/bin/env node\n", encoding="utf-8")


# --- Status handling -------------------------------------------------------
def test_status_file_is_created_with_all_providers(memory):
    status = mpc.get_provider_status()
    assert set(status["providers"]) == set(mpc.PROVIDERS)


def test_missing_provider_is_backfilled(memory):
    (memory / "provider_status.json").write_text(json.dumps({"providers": {"gemini": {"calls_today": 5}}}), encoding="utf-8")
    status = mpc.get_provider_status()
    assert status["providers"]["gemini"]["calls_today"] == 5
    assert status["providers"]["qwen"]["calls_today"] == 0


def test_corrupt_status_file_is_ignored(memory):
    (memory / "provider_status.json").write_text("{broken", encoding="utf-8")
    assert set(mpc.get_provider_status()["providers"]) == set(mpc.PROVIDERS)


def test_daily_reset(memory):
    yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
    (memory / "provider_status.json").write_text(
        json.dumps({"providers": {"gemini": {"calls_today": 99, "date": yesterday, "consecutive_errors": 2}}}),
        encoding="utf-8",
    )
    entry = mpc.get_provider_status()["providers"]["gemini"]
    assert entry["calls_today"] == 0
    assert entry["consecutive_errors"] == 0


def test_update_status_redacts_error(memory):
    token = "sk-" + "aAbBcCdDeEfFgGhHiIjJkKlLmMnNoOpPqQ"
    mpc.update_provider_status("gemini", False, f"failed with {token}")
    stored = (memory / "provider_status.json").read_text(encoding="utf-8")
    assert token not in stored
    assert "[REDACTED]" in stored


def test_update_status_counts_calls(memory):
    mpc.update_provider_status("gemini", True)
    mpc.update_provider_status("gemini", True)
    assert mpc.get_provider_status()["providers"]["gemini"]["calls_today"] == 2


# --- Availability ----------------------------------------------------------
def test_provider_unavailable_without_cli():
    can_use, reason = mpc.can_use_provider("gemini")
    assert can_use is False
    assert "Provider-CLI" in reason


def test_provider_available_with_cli(provider_cli):
    assert mpc.can_use_provider("gemini")[0] is True


def test_unknown_provider_is_rejected():
    can_use, reason = mpc.can_use_provider("does-not-exist")
    assert can_use is False
    assert "Unbekannter Provider" in reason


def test_daily_limit_blocks_provider(provider_cli, memory):
    limit = mpc.PROVIDERS["gemini"]["daily_limit"]
    (memory / "provider_status.json").write_text(
        json.dumps({"providers": {"gemini": {"calls_today": limit, "date": datetime.now().strftime("%Y-%m-%d")}}}),
        encoding="utf-8",
    )
    can_use, reason = mpc.can_use_provider("gemini")
    assert can_use is False
    assert "Tagesbudget erreicht" in reason


def test_cooldown_after_errors(provider_cli, memory):
    (memory / "provider_status.json").write_text(
        json.dumps({
            "providers": {
                "gemini": {
                    "calls_today": 1,
                    "consecutive_errors": 3,
                    "last_call": datetime.now().isoformat(),
                    "date": datetime.now().strftime("%Y-%m-%d"),
                }
            }
        }),
        encoding="utf-8",
    )
    can_use, reason = mpc.can_use_provider("gemini")
    assert can_use is False
    assert "Abklingzeit" in reason


def test_corrupt_last_call_does_not_crash(provider_cli, memory):
    (memory / "provider_status.json").write_text(
        json.dumps({"providers": {"gemini": {"calls_today": 1, "consecutive_errors": 3, "last_call": "kaputt"}}}),
        encoding="utf-8",
    )
    can_use, _reason = mpc.can_use_provider("gemini")
    assert can_use is True


def test_select_provider_prefers_priority(provider_cli):
    name, message = mpc.select_provider()
    assert name == "gemini"
    assert "gemini gewaehlt" in message


def test_select_provider_none_available():
    name, message = mpc.select_provider()
    assert name is None
    assert "Kein Provider verfuegbar" in message


# --- Calls -----------------------------------------------------------------
def test_call_provider_failure_is_recorded(provider_cli, memory, monkeypatch):
    monkeypatch.setattr(mpc.llm, "run_cli", lambda *a, **k: (False, "", "kaputt"))
    assert mpc.call_provider("gemini", "prompt") is None
    entry = mpc.get_provider_status()["providers"]["gemini"]
    assert entry["consecutive_errors"] == 1
    assert entry["last_error"] == "kaputt"


def test_call_provider_success(provider_cli, monkeypatch):
    monkeypatch.setattr(mpc.llm, "run_cli", lambda *a, **k: (True, '{"success": true, "output": "ok"}', ""))
    assert mpc.call_provider("gemini", "prompt") == "ok"


def test_call_provider_unparsable_response(provider_cli, memory, monkeypatch):
    monkeypatch.setattr(mpc.llm, "run_cli", lambda *a, **k: (True, "kein json", ""))
    assert mpc.call_provider("gemini", "prompt") is None
    assert mpc.get_provider_status()["providers"]["gemini"]["last_error"] == "unparsable CLI response"


def test_call_unknown_provider(monkeypatch):
    called = []
    monkeypatch.setattr(mpc.llm, "run_cli", lambda *a, **k: called.append(1) or (True, "{}", ""))
    assert mpc.call_provider("unbekannt", "p") is None
    assert called == []


# --- Consolidation ---------------------------------------------------------
def test_consolidation_without_flag(memory):
    assert mpc.consolidate_with_fallback() == (False, "Nichts zu konsolidieren")


def test_consolidation_without_events_file(memory):
    (memory / ".needs_consolidation").touch()
    assert mpc.consolidate_with_fallback() == (False, "Keine Events-Datei")


def test_consolidation_without_new_events(memory):
    (memory / "events.jsonl").write_text('{"action":"a"}\n', encoding="utf-8")
    (memory / "summaries.json").write_text('{"last_event_count": 1}', encoding="utf-8")
    (memory / ".needs_consolidation").touch()
    assert mpc.consolidate_with_fallback() == (False, "Keine neuen Events")
    assert not (memory / ".needs_consolidation").exists()


def test_consolidation_writes_summary(provider_cli, memory, monkeypatch):
    (memory / "events.jsonl").write_text('{"action":"a"}\n{"action":"b"}\n', encoding="utf-8")
    (memory / ".needs_consolidation").touch()
    monkeypatch.setattr(mpc, "call_provider", lambda name, prompt: "Zusammenfassung")
    success, message = mpc.consolidate_with_fallback()
    assert success is True
    assert "gemini" in message
    data = json.loads((memory / "summaries.json").read_text(encoding="utf-8"))
    assert data["latest_summary"] == "Zusammenfassung"
    assert data["last_event_count"] == 2
    assert data["last_provider"] == "gemini"
    assert data["consolidations"][-1]["events_processed"] == 2
    assert not (memory / ".needs_consolidation").exists()


def test_consolidation_uses_fallback(provider_cli, memory, monkeypatch):
    (memory / "events.jsonl").write_text('{"action":"a"}\n', encoding="utf-8")
    (memory / ".needs_consolidation").touch()

    def fake_call(name, prompt):
        return "Fallback-Text" if name == "qwen" else None

    monkeypatch.setattr(mpc, "call_provider", fake_call)
    success, message = mpc.consolidate_with_fallback()
    assert success is True
    assert "Fallback qwen" in message


def test_consolidation_fails_without_providers(memory, monkeypatch):
    (memory / "events.jsonl").write_text('{"action":"a"}\n', encoding="utf-8")
    (memory / ".needs_consolidation").touch()
    monkeypatch.setattr(mpc, "call_provider", lambda name, prompt: None)
    assert mpc.consolidate_with_fallback() == (False, "Alle Provider fehlgeschlagen")


def test_consolidation_ignores_malformed_events(provider_cli, memory, monkeypatch):
    (memory / "events.jsonl").write_text('{"action":"a"}\ngarbage\n', encoding="utf-8")
    (memory / ".needs_consolidation").touch()
    prompts = []

    def fake_call(name, prompt):
        prompts.append(prompt)
        return "ok"

    monkeypatch.setattr(mpc, "call_provider", fake_call)
    assert mpc.consolidate_with_fallback()[0] is True
    assert "garbage" not in prompts[0]


def test_consolidation_redacts_events_in_prompt(provider_cli, memory, monkeypatch):
    token = "sk-" + "aAbBcCdDeEfFgGhHiIjJkKlLmMnNoOpPqQ"
    (memory / "events.jsonl").write_text(json.dumps({"action": token}) + "\n", encoding="utf-8")
    (memory / ".needs_consolidation").touch()
    prompts = []
    monkeypatch.setattr(mpc, "call_provider", lambda name, prompt: prompts.append(prompt) or "ok")
    mpc.consolidate_with_fallback()
    assert token not in prompts[0]


# --- CLI -------------------------------------------------------------------
def test_status_command_outputs_provider_sections(provider_cli, capsys):
    assert mpc.main(["mpc.py", "status"]) == 0
    out = capsys.readouterr().out
    for name in ("GEMINI", "QWEN", "KIMI"):
        assert name in out


def test_daemon_is_bounded(memory):
    iterations = mpc.daemon_mode(max_iterations=2, sleep_fn=lambda _s: None)
    assert iterations == 2


def test_consolidation_cadence_matches_documented_five_minutes():
    """The README promises a 5 minute cadence for Pro subscribers."""
    assert config.consolidation_interval("pro") == 300
    assert config.consolidation_interval("free") == 900


def test_daemon_sleeps_for_the_configured_cadence(monkeypatch):
    slept = []
    monkeypatch.setattr(config, "CONSOLIDATOR_INTERVAL_SECONDS", 7)
    mpc.daemon_mode(max_iterations=1, sleep_fn=slept.append)
    assert slept == [7]


def test_daemon_processes_flag(provider_cli, memory, monkeypatch):
    (memory / ".needs_consolidation").touch()
    (memory / "events.jsonl").write_text('{"action":"a"}\n', encoding="utf-8")
    monkeypatch.setattr(mpc, "call_provider", lambda name, prompt: "ok")
    mpc.daemon_mode(max_iterations=1, sleep_fn=lambda _s: None)
    assert not (memory / ".needs_consolidation").exists()


def test_force_command_creates_flag(provider_cli, memory, monkeypatch, capsys):
    monkeypatch.setattr(mpc, "call_provider", lambda name, prompt: "ok")
    assert mpc.main(["mpc.py", "force"]) == 0
    assert "Keine Events-Datei" in capsys.readouterr().out


def test_unknown_command_returns_error(capsys):
    assert mpc.main(["mpc.py", "wat"]) == 1
    assert "Usage" in capsys.readouterr().out


# --- Exit codes ------------------------------------------------------------
def test_run_without_new_events_is_not_an_error(memory):
    """Nothing to consolidate is a no-op, not a failure."""
    assert mpc.main(["mpc.py", "run"]) == 0


def test_run_without_a_provider_is_an_error(memory, monkeypatch):
    """A consolidation that could not run must not report success."""
    (memory / ".needs_consolidation").touch()
    (memory / "events.jsonl").write_text('{"action":"a"}\n', encoding="utf-8")
    monkeypatch.setattr(mpc, "select_provider", lambda: (None, "No providers available"))
    assert mpc.main(["mpc.py", "run"]) == 1


def test_exit_code_mapping():
    assert mpc.exit_code_for(True, "Konsolidiert mit gemini") == 0
    assert mpc.exit_code_for(False, "Nichts zu konsolidieren") == 0
    assert mpc.exit_code_for(False, "Keine neuen Events") == 0
    assert mpc.exit_code_for(False, "Alle Provider fehlgeschlagen") == 1
    assert mpc.exit_code_for(False, "Kein Provider verfuegbar") == 1
