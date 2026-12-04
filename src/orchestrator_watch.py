#!/usr/bin/env python3
"""Watch daemon: detects a stalled Ralph loop and writes hints.

The daemon is a classic poll loop, so the state machine is separated from the
loop itself: ``WatchState.observe()`` is pure and unit testable, and the loop
accepts injected clock/sleep functions to stay fast in tests.
"""

import os
import signal
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

import orchestrator_cli_client as llm
import orchestrator_config as config
import orchestrator_io as io_utils
import orchestrator_prompts as prompts
import orchestrator_service as service

CHANGE = "change"
STALL = "stall"
ESCALATE = "escalate"


def file_hash(path: Path) -> str:
    """Content hash used for change detection (empty string when absent)."""
    import hashlib

    try:
        if not path.exists() or not path.is_file():
            return ""
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ""


class WatchState:
    """Tracks plan-file changes and decides when to intervene."""

    def __init__(
        self,
        last_hash: str,
        started_at: float,
        threshold: int = config.STALL_THRESHOLD,
        max_interventions: int = config.MAX_STALL_INTERVENTIONS,
    ) -> None:
        self.last_hash = last_hash
        self.last_change_time = started_at
        self.started_at = started_at
        self.threshold = threshold
        self.max_interventions = max_interventions
        self.interventions = 0
        self.last_stall_seconds = 0.0

    def observe(self, current_hash: str, now: float) -> Optional[str]:
        """Advance the state machine. Returns CHANGE, STALL, ESCALATE or None."""
        if current_hash != self.last_hash:
            self.last_hash = current_hash
            self.last_change_time = now
            self.interventions = 0
            return CHANGE

        stalled_for = now - self.last_change_time
        if stalled_for <= self.threshold:
            return None

        # Remember the measured duration before the timer is reset. The caller
        # reads it right after observe(), and a plain stalled_for() call would
        # always report 0 because the timer was just pushed forward.
        self.last_stall_seconds = stalled_for
        self.last_change_time = now
        self.interventions += 1
        if self.interventions >= self.max_interventions:
            return ESCALATE
        return STALL

    def stalled_for(self, now: float) -> float:
        return max(now - self.last_change_time, 0.0)

    def last_stall_duration(self) -> float:
        """Duration of the most recent stall, measured before the timer reset."""
        return self.last_stall_seconds


# --- Hint file -------------------------------------------------------------
def write_hint(hint: str, priority: str = "INFO") -> None:
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    content = (
        "# Orchestrator Hint\n"
        f"**Zeit:** {stamp}\n"
        f"**Prioritaet:** {io_utils.short(priority, 40)}\n\n"
        f"{io_utils.short(hint, config.MAX_HINT_BYTES // 2)}\n\n"
        "---\n"
        "*Diese Datei wird automatisch vom Orchestrator generiert.*\n"
        "*Ralph sollte diese Hinweise beruecksichtigen.*\n"
    )
    try:
        io_utils.atomic_write_text(config.ORCHESTRATOR_HINTS, content, config.MAX_HINT_BYTES)
        print(f"[{stamp}] Hint geschrieben: {io_utils.short(hint, 60)}")
    except (OSError, ValueError) as exc:
        print(f"WARN: Hint konnte nicht geschrieben werden: {exc}", file=sys.stderr)


def clear_hint() -> None:
    try:
        if config.ORCHESTRATOR_HINTS.is_symlink():
            print("WARN: Hint-Datei ist ein Symlink - wird nicht geloescht", file=sys.stderr)
            return
        config.ORCHESTRATOR_HINTS.unlink(missing_ok=True)
    except OSError as exc:
        print(f"WARN: Hint konnte nicht geloescht werden: {exc}", file=sys.stderr)


# --- Interventions ---------------------------------------------------------
def intervene_stall(stall_duration: float) -> None:
    events = service.load_events(20)
    current_plan = io_utils.load_file_if_exists(config.FIX_PLAN_FILE)
    events_text = "\n".join(
        f"- {io_utils.short(e.get('action', str(e)[:50]), 80)}" for e in events[-5:]
    ) if events else "Keine Events"

    response = llm.call_llm(
        prompts.stall_intervention_prompt(int(stall_duration), current_plan, events_text),
        "gemini-2.0-flash",
    )
    if response:
        write_hint(response, "WARNUNG")
        service.log_decision("watch_intervene", f"stall:{int(stall_duration)}s", response[:200])
    else:
        write_hint(
            "Orchestrator konnte keine Analyse durchfuehren. Bitte manuell mit 'orchestrate stuck' pruefen.",
            "FEHLER",
        )


def intervene_escalate() -> None:
    print("  -> LLM fuer Neuplanung...")
    events = service.load_events(50)
    current_plan = io_utils.load_file_if_exists(config.FIX_PLAN_FILE)
    events_text = service.format_events(events, 20)

    response = llm.call_llm(prompts.escalation_prompt(current_plan, events_text), "gemini-2.0-flash")
    if response:
        write_hint(response, "ESKALATION")
        service.log_decision("watch_escalate", "multiple_stalls", response[:300])
        if "UEBERSPRINGE" in response.upper() or "SKIP" in response.upper():
            print("  -> Empfehlung: Task ueberspringen (siehe Hint-Datei)")


# --- PID handling ----------------------------------------------------------
def _is_plausible_pid(pid: int) -> Tuple[bool, str]:
    if pid <= 1:
        return False, "refusing to signal pid <= 1"
    if pid == os.getpid():
        return False, "pid file points at this process"
    return True, ""


def _pid_looks_like_orchestrator(pid: int) -> bool:
    """Best-effort identity check before sending a signal (POSIX only)."""
    if os.name == "nt":
        return True
    cmdline_path = Path(f"/proc/{pid}/cmdline")
    if not cmdline_path.exists():
        return True
    try:
        cmdline = cmdline_path.read_bytes().decode("utf-8", errors="replace").replace("\x00", " ")
    except OSError:
        return False
    return "orchestr" in cmdline.lower()


def read_pid_file(path: Path) -> Optional[int]:
    raw = io_utils.read_text_limited(path, 4096)
    if not raw or not raw.strip():
        return None
    pid_text = raw.strip()
    if pid_text.startswith("{"):
        import json

        try:
            data = json.loads(pid_text)
        except ValueError:
            return None
        pid_text = str(data.get("pid", ""))
    try:
        pid = int(pid_text)
    except (TypeError, ValueError):
        return None
    return pid if pid > 0 else None


def write_pid_file(path: Path) -> None:
    import json

    payload = json.dumps({"pid": os.getpid(), "started": time.strftime("%Y-%m-%dT%H:%M:%S")})
    io_utils.atomic_write_text(path, payload, 4096)


def watch_status(pid_file: Optional[Path] = None) -> int:
    """Print the PID of a live watch daemon (empty when none is running)."""
    target = pid_file if pid_file is not None else config.WATCH_PID_FILE
    pid = read_pid_file(target)
    if pid is None:
        return 1
    plausible, reason = _is_plausible_pid(pid)
    if not plausible:
        print(f"WARN: unsafe pid file ({reason})", file=sys.stderr)
        return 1
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return 1
    except (PermissionError, OSError):
        return 1
    print(pid)
    return 0


def _read_ralph_status() -> Dict[str, Any]:
    """Read Ralph's status file.

    Ralph writes ``status.json``; ``.ralph_status.json`` is accepted as a
    fallback so an installation that used the old name keeps working.
    """
    for candidate in (config.STATUS_FILE, config.RALPH_STATUS_FILE):
        data = io_utils.load_json(candidate, {})
        if isinstance(data, dict) and data:
            return data
    return {}


def daemon_running(pid_file: Optional[Path] = None) -> bool:
    """True when a watch daemon is alive.

    Used so the tool does not tell the user that a daemon will pick up a
    change when no daemon is running at all.
    """
    target = pid_file if pid_file is not None else config.WATCH_PID_FILE
    pid = read_pid_file(target)
    if pid is None:
        return False
    plausible, _reason = _is_plausible_pid(pid)
    if not plausible:
        return False
    try:
        os.kill(pid, 0)
    except (ProcessLookupError, PermissionError, OSError):
        return False
    return True


def stop_daemon(pid_file: Optional[Path] = None) -> int:
    target = pid_file if pid_file is not None else config.WATCH_PID_FILE
    pid = read_pid_file(target)
    if pid is None:
        print("Kein Watch Daemon aktiv")
        return 0

    plausible, reason = _is_plausible_pid(pid)
    if not plausible:
        print(f"ERROR: Unsichere PID-Datei ({reason}) - Signal abgelehnt", file=sys.stderr)
        return 1
    if not _pid_looks_like_orchestrator(pid):
        print(f"ERROR: PID {pid} gehoert nicht zum Orchestrator - Signal abgelehnt", file=sys.stderr)
        return 1

    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        print("Watch Daemon war nicht aktiv")
    except (PermissionError, OSError) as exc:
        print(f"ERROR: Fehler beim Stoppen: {exc}", file=sys.stderr)
        return 1
    else:
        print(f"Watch Daemon gestoppt (PID: {pid})")

    try:
        target.unlink(missing_ok=True)
    except OSError:
        pass
    return 0


# --- Daemon loop -----------------------------------------------------------
def _install_signal_handlers() -> None:
    def handler(signum, frame):  # pragma: no cover - only on real signals
        print("\nWatch Daemon beendet.")
        try:
            config.WATCH_PID_FILE.unlink(missing_ok=True)
        except OSError:
            pass
        raise SystemExit(0)

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, handler)
        except (ValueError, OSError):
            # Not the main thread (e.g. in tests) - no signal handling needed.
            continue


def run_watch_daemon(
    interval: int = config.WATCH_INTERVAL,
    max_iterations: int = config.MAX_WATCH_ITERATIONS,
    sleep_fn: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.time,
    pid_file: Optional[Path] = None,
    threshold: int = config.STALL_THRESHOLD,
) -> int:
    """Poll the plan file until stopped. Returns the number of iterations run."""
    pid_path = pid_file if pid_file is not None else config.WATCH_PID_FILE
    print("=" * 60)
    print("ORCHESTRATOR WATCH DAEMON")
    print("=" * 60)
    print(f"Ueberwache: {config.FIX_PLAN_FILE.absolute()}")
    print(f"Check-Intervall: {interval}s")
    print(f"Stillstand-Schwelle: {threshold}s")
    print("=" * 60)

    _install_signal_handlers()
    try:
        write_pid_file(pid_path)
    except (OSError, ValueError) as exc:
        print(f"WARN: PID-Datei nicht schreibbar: {exc}", file=sys.stderr)

    state = WatchState(file_hash(config.FIX_PLAN_FILE), clock(), threshold=threshold)
    iteration = 0
    try:
        while True:
            if max_iterations and iteration >= max_iterations:
                print("Maximale Iterationen erreicht - Daemon beendet.")
                break
            sleep_fn(interval)
            iteration += 1
            try:
                action = state.observe(file_hash(config.FIX_PLAN_FILE), clock())
                stamp = time.strftime("%H:%M:%S")
                if action == CHANGE:
                    print(f"[{stamp}] Aenderung erkannt in @fix_plan.md")
                    clear_hint()
                elif action == STALL:
                    stall_seconds = state.last_stall_duration()
                    print(f"[{stamp}] WARN: Stillstand erkannt ({int(stall_seconds)}s)")
                    print(f"  -> Intervention {state.interventions}/{state.max_interventions}")
                    intervene_stall(stall_seconds)
                elif action == ESCALATE:
                    print(f"[{stamp}] WARN: Stillstand erkannt - Eskalation")
                    print("  -> Fuehre vollstaendige Neuplanung durch...")
                    intervene_escalate()
                else:
                    status = _read_ralph_status()
                    if isinstance(status, dict) and status.get("status"):
                        print(f"[{stamp}] Ralph: {status.get('status')}, keine Aenderung seit "
                              f"{int(state.stalled_for(clock()))}s")
                    else:
                        print(f"[{stamp}] Ueberwache... (keine Aenderung seit "
                              f"{int(state.stalled_for(clock()))}s)")
            except (OSError, ValueError) as exc:
                print(f"[{time.strftime('%H:%M:%S')}] Fehler: {exc}", file=sys.stderr)
    finally:
        try:
            pid_path.unlink(missing_ok=True)
        except OSError:
            pass
    return iteration
