#!/usr/bin/env python3
"""Bounded, offline-testable wrapper around the provider CLI wrappers.

The CLIs are invoked as ``node <cli-wrapper>`` with a JSON payload on stdin.
Output is captured into temporary files (never unbounded pipes), so a noisy or
hostile child process cannot exhaust memory. Errors are redacted before they
reach logs or the provider status file.
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import orchestrator_config as config
import orchestrator_io as io_utils
import orchestrator_ui as ui


class LlmError(Exception):
    """A provider call that failed, with the reason and the way out.

    ``steps`` holds the remedy lines as (label, value) pairs, so a caller can
    show cause and remedy as one block instead of printing the failure twice.
    """

    def __init__(self, cause: str, steps: Optional[Sequence[Tuple[str, str]]] = None):
        super().__init__(cause)
        self.cause = cause
        self.steps: List[Tuple[str, str]] = list(steps or [])

    def __str__(self) -> str:
        lines = [self.cause]
        for label, value in self.steps:
            lines.append(f"  {label:<{ui.STEP_WIDTH}}: {value}")
        return "\n".join(lines)


def _decode(raw: bytes, limit: int) -> str:
    return raw[:limit].decode("utf-8", errors="replace")


def missing_cli_error(cli_path: Path) -> LlmError:
    """Explain which provider CLI is missing and how to provide it.

    A bare "CLI not found" leaves a new user without a next step, so the error
    names the file, the directory it belongs in and the two ways to fix it.
    The directory is shortened for display: the full path only adds noise.
    """
    return LlmError(
        f"Provider-CLI '{cli_path.name}' nicht gefunden",
        [
            ("erwartet", ui.display_path(cli_path)),
            ("Behebung", f"{config.PYTHON_COMMAND} provider-clis/install.py"),
            ("Vertrag", "docs/provider-cli.md"),
            ("Diagnose", "orchestrate doctor"),
        ],
    )


def run_cli(
    cli_path: Path,
    payload: Dict[str, Any],
    timeout: int = config.LLM_TIMEOUT_SECONDS,
    node_bin: str = config.NODE_BIN,
) -> Tuple[bool, str, str]:
    """Run a provider CLI. Returns (ok, stdout, redacted_error)."""
    if not cli_path.exists() or not cli_path.is_file():
        return False, "", str(missing_cli_error(cli_path))

    stdout_file = tempfile.TemporaryFile()
    stderr_file = tempfile.TemporaryFile()
    try:
        try:
            completed = subprocess.run(
                [node_bin, str(cli_path)],
                input=json.dumps(payload),
                stdout=stdout_file,
                stderr=stderr_file,
                text=True,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return False, "", f"Timeout after {timeout}s"
        except (OSError, ValueError) as exc:
            return False, "", f"Could not start CLI: {io_utils.short(exc, 200)}"

        stdout_file.seek(0)
        stderr_file.seek(0)
        stdout = _decode(stdout_file.read(), config.MAX_CLI_STDOUT_BYTES)
        stderr = _decode(stderr_file.read(), config.MAX_CLI_STDERR_BYTES)

        if completed.returncode != 0:
            return False, stdout, io_utils.short(stderr or "CLI exited nonzero", 400)
        return True, stdout, ""
    finally:
        stdout_file.close()
        stderr_file.close()


def parse_cli_response(stdout: str) -> Optional[str]:
    """Extract the textual answer from a CLI JSON response.

    Tolerates wrappers that print a banner before the JSON object by trying the
    whole payload first and then each line from the end.
    """
    if not stdout or not stdout.strip():
        return None
    candidates = [stdout.strip()]
    candidates.extend(reversed([line.strip() for line in stdout.splitlines() if line.strip()]))
    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
        except (json.JSONDecodeError, ValueError):
            continue
        if not isinstance(parsed, dict):
            continue
        if parsed.get("success") is False:
            return None
        output = parsed.get("output")
        if isinstance(output, str):
            return output
    return None


def call_llm(
    prompt: str,
    model: str = "gemini-2.0-flash",
    cli_path: Optional[Path] = None,
    extra_payload: Optional[Dict[str, Any]] = None,
) -> str:
    """Call the Gemini CLI wrapper and return its answer.

    Raises ``LlmError`` when the provider cannot be reached or answers
    something unusable. The caller decides how to present the failure, so the
    same failure is never printed twice.
    """
    target = cli_path if cli_path is not None else config.gemini_cli_path()
    if not target.is_file():
        raise missing_cli_error(target)

    payload: Dict[str, Any] = {"prompt": prompt, "model": model, "yolo": True}
    if extra_payload:
        payload.update(extra_payload)

    ok, stdout, error = run_cli(target, payload)
    if not ok:
        raise LlmError(
            "Der Provider-Aufruf ist fehlgeschlagen.",
            [("Detail", io_utils.short(error, 300))],
        )

    answer = parse_cli_response(stdout)
    if answer is None:
        raise LlmError("Die Antwort des Providers war nicht lesbar.", [])
    return answer


def node_available(node_bin: str = config.NODE_BIN) -> bool:
    """Best-effort check that the node binary is callable (no network involved)."""
    try:
        completed = subprocess.run(
            [node_bin, "--version"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
            check=False,
        )
        return completed.returncode == 0
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return False


def ensure_utf8_stdio() -> None:
    """Make console output survive umlauts/emoji on legacy Windows code pages."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            continue


def temp_dir_inside(base: Path) -> str:
    """Create a temp directory under `base` (used to keep test artifacts local)."""
    base.mkdir(parents=True, exist_ok=True)
    return tempfile.mkdtemp(dir=str(base), prefix="orchestrator-")


def env_flag(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}
