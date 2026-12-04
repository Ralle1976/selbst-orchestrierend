"""Tests for the watch daemon state machine, hint file and PID handling."""

import os

import pytest

import orchestrator_config as config
import orchestrator_daemon as daemon
import orchestrator_io as io_utils
import orchestrator_watch as watch


# --- State machine ---------------------------------------------------------
def test_first_observation_reports_change():
    state = watch.WatchState("hash-a", 100.0, threshold=10)
    assert state.observe("hash-a", 105.0) is None
    assert state.observe("hash-b", 106.0) == watch.CHANGE


def test_no_stall_below_threshold():
    state = watch.WatchState("h", 0.0, threshold=60)
    assert state.observe("h", 59.0) is None


def test_stall_then_change_resets_counter():
    state = watch.WatchState("h", 0.0, threshold=10, max_interventions=3)
    assert state.observe("h", 11.0) == watch.STALL
    assert state.interventions == 1
    assert state.observe("other", 12.0) == watch.CHANGE
    assert state.interventions == 0


def test_escalates_after_max_interventions():
    state = watch.WatchState("h", 0.0, threshold=10, max_interventions=3)
    assert state.observe("h", 11.0) == watch.STALL
    assert state.observe("h", 22.0) == watch.STALL
    assert state.observe("h", 33.0) == watch.ESCALATE


def test_stalled_for_is_never_negative():
    state = watch.WatchState("h", 100.0)
    assert state.stalled_for(50.0) == 0.0


def test_stall_reports_the_measured_duration():
    """observe() pushes the timer forward, so the duration is captured before.

    Without the separate counter the caller would always read 0 seconds and
    the daemon would lose the one number it is built to report.
    """
    state = watch.WatchState("h", 0.0, threshold=10, max_interventions=3)
    assert state.observe("h", 45.0) == watch.STALL
    assert state.last_stall_duration() == 45.0
    assert state.last_stall_duration() > 0


def test_file_hash_detects_content_change(work):
    path = work / "plan.md"
    path.write_text("a", encoding="utf-8")
    first = watch.file_hash(path)
    path.write_text("b", encoding="utf-8")
    assert first != watch.file_hash(path)
    assert watch.file_hash(work / "absent.md") == ""


# --- Hint file -------------------------------------------------------------
def test_write_hint_creates_file(work):
    watch.write_hint("Naechster Schritt: Tests laufen lassen", "WARNUNG")
    content = (work / ".orchestrator_hints.md").read_text(encoding="utf-8")
    assert "Naechster Schritt" in content
    assert "WARNUNG" in content


def test_write_hint_caps_size(work):
    watch.write_hint("x" * 100_000)
    size = (work / ".orchestrator_hints.md").stat().st_size
    assert size <= config.MAX_HINT_BYTES


def test_write_hint_redacts_tokens(work):
    token = "sk-" + "aAbBcCdDeEfFgGhHiIjJkKlLmMnNoOpPqQ"
    watch.write_hint(f"Nutze {token}")
    assert token not in (work / ".orchestrator_hints.md").read_text(encoding="utf-8")


def test_clear_hint_removes_file(work):
    (work / ".orchestrator_hints.md").write_text("x", encoding="utf-8")
    watch.clear_hint()
    assert not (work / ".orchestrator_hints.md").exists()


def test_clear_hint_keeps_symlink(work):
    target = work.parent / "outside.md"
    target.write_text("keep", encoding="utf-8")
    link = work / ".orchestrator_hints.md"
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not permitted")
    watch.clear_hint()
    assert target.exists()


# --- PID handling ----------------------------------------------------------
@pytest.mark.parametrize(
    "content,expected",
    [
        ("1234", 1234),
        ('{"pid": 4321, "started": "x"}', 4321),
        ("abc", None),
        ("0", None),
        ("-5", None),
        ("", None),
        ('{"pid": "x"}', None),
        ('{"pid": 12, "started": "x"}', 12),
    ],
)
def test_read_pid_file_variants(work, content, expected):
    path = work / "pid"
    path.write_text(content, encoding="utf-8")
    assert daemon.read_pid_file(path) == expected


def test_read_pid_file_missing(work):
    assert daemon.read_pid_file(work / "nope") is None


@pytest.mark.parametrize("pid", [0, 1, -1, os.getpid()])
def test_unsafe_pids_are_rejected(pid):
    plausible, reason = daemon._is_plausible_pid(pid)
    assert plausible is False
    assert reason


def test_stop_daemon_refuses_pid_one(work, capsys):
    pid_file = work / "pid"
    pid_file.write_text("1", encoding="utf-8")
    assert daemon.stop_daemon(pid_file) == 1
    assert "abgelehnt" in capsys.readouterr().err


def test_stop_daemon_refuses_own_pid(work, capsys):
    pid_file = work / "pid"
    pid_file.write_text(str(os.getpid()), encoding="utf-8")
    assert daemon.stop_daemon(pid_file) == 1
    assert "abgelehnt" in capsys.readouterr().err


def test_stop_daemon_without_file(work, capsys):
    assert daemon.stop_daemon(work / "pid") == 0
    assert "Kein Watch-Daemon aktiv" in capsys.readouterr().out


def test_stop_daemon_signals_mock(work, monkeypatch, capsys):
    pid_file = work / "pid"
    pid_file.write_text('{"pid": 424242}', encoding="utf-8")
    sent = []
    monkeypatch.setattr(daemon.os, "kill", lambda pid, sig: sent.append(pid))
    monkeypatch.setattr(daemon, "_pid_looks_like_orchestrator", lambda pid: True)
    assert daemon.stop_daemon(pid_file) == 0
    assert sent == [424242]
    assert not pid_file.exists()


def test_stop_daemon_rejects_foreign_process(work, monkeypatch, capsys):
    pid_file = work / "pid"
    pid_file.write_text("424242", encoding="utf-8")
    monkeypatch.setattr(daemon, "_pid_looks_like_orchestrator", lambda pid: False)
    assert daemon.stop_daemon(pid_file) == 1
    assert "gehoert nicht zum Orchestrator" in capsys.readouterr().err
    assert pid_file.exists()


def test_watch_status_without_daemon(work):
    assert daemon.watch_status(work / "pid") == 1


def test_write_pid_file_contains_own_pid(work):
    path = work / "pid"
    daemon.write_pid_file(path)
    assert daemon.read_pid_file(path) == os.getpid()


# --- Interventions ---------------------------------------------------------
def test_intervene_stall_writes_hint(work, monkeypatch):
    monkeypatch.setattr(watch.llm, "call_llm", lambda *a, **k: "Pruefe die Logs")
    watch.intervene_stall(200)
    assert "Pruefe die Logs" in (work / ".orchestrator_hints.md").read_text(encoding="utf-8")


def test_intervene_stall_falls_back_when_llm_unavailable(work, monkeypatch):
    monkeypatch.setattr(watch.llm, "call_llm", lambda *a, **k: None)
    watch.intervene_stall(200)
    assert "manuell" in (work / ".orchestrator_hints.md").read_text(encoding="utf-8")


def test_intervene_escalate_writes_escalation_hint(work, monkeypatch):
    monkeypatch.setattr(watch.llm, "call_llm", lambda *a, **k: "SKIP Task 2")
    watch.intervene_escalate()
    content = (work / ".orchestrator_hints.md").read_text(encoding="utf-8")
    assert "ESKALATION" in content


# --- Daemon loop -----------------------------------------------------------
def test_daemon_runs_bounded_iterations(work, monkeypatch):
    (work / "@fix_plan.md").write_text("# Plan\n- [ ] A\n", encoding="utf-8")
    iterations = watch.run_watch_daemon(
        interval=0, max_iterations=3, sleep_fn=lambda _s: None, clock=lambda: 100.0, pid_file=work / "pid"
    )
    assert iterations == 3


def test_daemon_cleans_pid_file(work):
    watch.run_watch_daemon(
        interval=0, max_iterations=1, sleep_fn=lambda _s: None, clock=lambda: 100.0, pid_file=work / "pid"
    )
    assert not (work / "pid").exists()


def test_daemon_intervenes_on_stall(work, monkeypatch):
    clock = {"now": 0.0}
    monkeypatch.setattr(watch.llm, "call_llm", lambda *a, **k: "Hinweis vom Daemon")
    watch.run_watch_daemon(
        interval=0,
        max_iterations=2,
        sleep_fn=lambda _s: clock.update(now=clock["now"] + 100),
        clock=lambda: clock["now"],
        pid_file=work / "pid",
        threshold=1,
    )
    assert (work / ".orchestrator_hints.md").exists()


def test_daemon_clears_hint_on_change(work):
    plan = work / "@fix_plan.md"
    plan.write_text("# Plan\n- [ ] A\n", encoding="utf-8")
    hint = work / ".orchestrator_hints.md"
    hint.write_text("alt", encoding="utf-8")
    steps = {"n": 0}

    def fake_sleep(_seconds):
        steps["n"] += 1
        if steps["n"] == 1:
            plan.write_text("# Plan\n- [x] A\n", encoding="utf-8")

    watch.run_watch_daemon(
        interval=0, max_iterations=2, sleep_fn=fake_sleep, clock=lambda: float(steps["n"]) * 10, pid_file=work / "pid"
    )
    assert not hint.exists()


def test_daemon_survives_unreadable_state(work, monkeypatch):
    def boom(*_a, **_k):
        raise OSError("boom")

    monkeypatch.setattr(io_utils, "load_json", boom)
    iterations = watch.run_watch_daemon(
        interval=0, max_iterations=1, sleep_fn=lambda _s: None, clock=lambda: 1.0, pid_file=work / "pid"
    )
    assert iterations == 1
