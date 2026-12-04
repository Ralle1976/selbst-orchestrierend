#!/usr/bin/env python3
"""Process lifecycle of the watch daemon.

The daemon writes its PID to a file and checks that file before signalling
anything. All of that lives here, so the rest of the watch module only has to
decide *when* to intervene.
"""

from __future__ import annotations

import json
import os
import signal
import sys
import time
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import orchestrator_config as config
import orchestrator_io as io_utils
import orchestrator_ui as ui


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


def read_ralph_status() -> Dict[str, Any]:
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
        ui.info("Kein Watch-Daemon aktiv")
        return 0

    plausible, reason = _is_plausible_pid(pid)
    if not plausible:
        ui.error_block("Signal abgelehnt.", f"Unsichere PID-Datei ({reason})")
        return 1
    if not _pid_looks_like_orchestrator(pid):
        ui.error_block("Signal abgelehnt.", f"PID {pid} gehoert nicht zum Orchestrator")
        return 1

    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        ui.info("Watch-Daemon war nicht aktiv")
    except (PermissionError, OSError) as exc:
        ui.error_block("Fehler beim Stoppen.", str(exc))
        return 1
    else:
        ui.ok(f"Watch-Daemon gestoppt (PID: {pid})")

    try:
        target.unlink(missing_ok=True)
    except OSError:
        pass
    return 0
