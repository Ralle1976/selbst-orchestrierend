"""Tests for the provider CLI wrappers, the installer and `orchestrate doctor`.

The wrapper contract is the seam between the orchestrator and an AI provider.
It is easy to break silently, so the contract is pinned here: request shape,
response shape, one line of JSON, exit code 0.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import orchestrator_cli_client as llm
import orchestrator_config as config
import orchestrator_doctor as doctor
import orchestrator_ui as ui

REPO = Path(__file__).resolve().parents[1]
WRAPPER_SOURCE = REPO / "provider-clis" / "provider-cli.js"
INSTALLER = REPO / "provider-clis" / "install.py"

node_required = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


# --- The shipped wrapper ---------------------------------------------------
def test_wrapper_source_exists():
    assert WRAPPER_SOURCE.is_file(), "the provider wrapper must ship with the repository"


def test_installer_creates_one_wrapper_per_provider(tmp_path):
    result = subprocess.run(
        [sys.executable, str(INSTALLER), "--dir", str(tmp_path)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    for provider in ("gemini", "qwen", "kimi"):
        installed = tmp_path / f"{provider}-cli"
        assert installed.is_file(), f"{provider}-cli was not installed"
        assert installed.read_bytes() == WRAPPER_SOURCE.read_bytes()


def test_installer_does_not_overwrite_without_force(tmp_path):
    target = tmp_path / "gemini-cli"
    target.write_text("custom", encoding="utf-8")

    subprocess.run(
        [sys.executable, str(INSTALLER), "--dir", str(tmp_path)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert target.read_text(encoding="utf-8") == "custom"

    subprocess.run(
        [sys.executable, str(INSTALLER), "--dir", str(tmp_path), "--force"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert target.read_bytes() == WRAPPER_SOURCE.read_bytes()


def _write_fake_provider(directory: Path, name: str, answer: str) -> Path:
    """Put a fake provider CLI on PATH that answers with a fixed text."""
    directory.mkdir(parents=True, exist_ok=True)
    script = directory / "fake_provider.js"
    script.write_text(
        "let raw='';process.stdin.on('data',d=>raw+=d);"
        "process.stdin.on('end',()=>{"
        f"process.stdout.write({json.dumps(answer)});"
        "});",
        encoding="utf-8",
    )
    shim = directory / name
    shim.write_text(
        '#!/bin/sh\nexec node "$(dirname "$0")/fake_provider.js" "$@"\n',
        encoding="utf-8",
    )
    shim.chmod(0o755)
    return shim


def _install_wrapper(directory: Path, name: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    wrapper = directory / name
    shutil.copyfile(WRAPPER_SOURCE, wrapper)
    return wrapper


def _run_wrapper(wrapper: Path, payload: dict):
    return subprocess.run(
        ["node", str(wrapper)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        timeout=60,
    )


@node_required
@pytest.mark.skipif(os.name == "nt", reason="needs a directly executable provider binary")
def test_wrapper_speaks_the_documented_contract(tmp_path, monkeypatch):
    """The wrapper answers with one line of JSON and exits 0."""
    bin_dir = tmp_path / "bin"
    _write_fake_provider(bin_dir, "gemini", "antwort des providers")
    monkeypatch.setenv("PATH", str(bin_dir) + os.pathsep + os.environ.get("PATH", ""))

    wrapper = _install_wrapper(tmp_path / "wrapper_cli", "gemini-cli")
    result = _run_wrapper(wrapper, {"prompt": "hallo", "model": "gemini-2.0-flash", "yolo": True})

    assert result.returncode == 0, result.stderr
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    assert len(lines) == 1, "the answer must be exactly one line of JSON"
    payload = json.loads(lines[0])
    assert payload["success"] is True
    assert payload["output"] == "antwort des providers"


@node_required
@pytest.mark.skipif(os.name == "nt", reason="needs a directly executable provider binary")
def test_wrapper_derives_the_provider_from_its_filename(tmp_path, monkeypatch):
    """qwen-cli calls the qwen binary, not the gemini one."""
    bin_dir = tmp_path / "bin"
    _write_fake_provider(bin_dir, "qwen", "von qwen")
    monkeypatch.setenv("PATH", str(bin_dir) + os.pathsep + os.environ.get("PATH", ""))

    wrapper = _install_wrapper(tmp_path / "wrapper_cli", "qwen-cli")
    result = _run_wrapper(wrapper, {"prompt": "hallo", "model": "qwen3-turbo"})

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout.strip())["output"] == "von qwen"


@node_required
@pytest.mark.skipif(os.name != "nt", reason="Windows batch wrapper handling")
def test_wrapper_refuses_a_windows_batch_wrapper(tmp_path, monkeypatch):
    """A batch file must not be routed through cmd.exe: the prompt would be
    interpreted as shell syntax. The wrapper says so instead."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "gemini.cmd").write_text("@echo off\r\necho hallo\r\n", encoding="utf-8")
    monkeypatch.setenv("PATH", str(bin_dir) + os.pathsep + os.environ.get("PATH", ""))

    wrapper = _install_wrapper(tmp_path / "wrapper_cli", "gemini-cli")
    result = _run_wrapper(wrapper, {"prompt": "hallo & calc"})

    assert result.returncode != 0
    assert "batch" in result.stderr.lower()
    assert "Git Bash" in result.stderr or "WSL" in result.stderr


@node_required
def test_wrapper_rejects_an_unknown_provider_name(tmp_path):
    wrapper = _install_wrapper(tmp_path / "wrapper_cli", "unbekannt-cli")
    result = _run_wrapper(wrapper, {"prompt": "hallo"})

    assert result.returncode != 0
    assert "Unknown provider wrapper" in result.stderr


@node_required
def test_wrapper_rejects_a_request_without_prompt(tmp_path):
    wrapper = _install_wrapper(tmp_path / "wrapper_cli", "gemini-cli")
    result = _run_wrapper(wrapper, {"model": "gemini-2.0-flash"})

    assert result.returncode != 0
    assert "prompt" in result.stderr


# --- The error message -----------------------------------------------------
def test_missing_cli_error_names_the_file_and_the_remedy(tmp_path):
    missing = tmp_path / "gemini-cli"
    message = str(llm.missing_cli_error(missing))

    assert "gemini-cli" in message
    # The absolute path is shortened: the error must not leak the local
    # directory layout, but it still has to name the file that is missing.
    assert str(tmp_path) not in message
    assert "gemini-cli" in ui.display_path(missing)
    assert "provider-clis/install.py" in message
    assert "orchestrate doctor" in message


def test_run_cli_reports_the_actionable_error(tmp_path):
    ok, _stdout, error = llm.run_cli(tmp_path / "gemini-cli", {"prompt": "x"})
    assert ok is False
    assert "orchestrate doctor" in error


# --- orchestrate doctor ----------------------------------------------------
def test_doctor_fails_when_the_provider_wrapper_is_missing(capsys, isolated_env):
    exit_code = doctor.run_doctor()
    output = capsys.readouterr().out

    assert exit_code == 1
    assert "gemini-cli" in output
    assert "provider-clis/install.py" in output


def test_doctor_passes_when_the_provider_wrapper_exists(capsys, isolated_env, fake_cli):
    exit_code = doctor.run_doctor()
    output = capsys.readouterr().out

    assert exit_code == 0, output
    assert "ERGEBNIS" in output


def test_doctor_lists_optional_extras_as_informational(capsys, isolated_env, fake_cli):
    doctor.run_doctor()
    output = capsys.readouterr().out

    # tmux and jq are optional: they must never make the doctor fail.
    assert "tmux" in output
    assert "jq" in output


def test_doctor_uses_the_configured_cli_directory(capsys, isolated_env, fake_cli):
    doctor.run_doctor()
    output = capsys.readouterr().out
    # The path is shortened for display, but it still names the wrapper file.
    assert "gemini-cli" in output
    assert str(config.gemini_cli_path()) not in output


def test_doctor_is_reachable_as_an_orchestrate_subcommand(capsys, isolated_env):
    result = subprocess.run(
        [sys.executable, str(REPO / "src" / "gemini_orchestrator.py"), "doctor"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        env=dict(os.environ),
    )
    assert "Orchestrator-Diagnose" in result.stdout
    assert result.returncode == 1


# --- The add hint ----------------------------------------------------------
def test_add_does_not_claim_a_watch_daemon_is_running(capsys, work):
    from orchestrator_session import add_task

    assert add_task("Neue Aufgabe") == 0
    output = capsys.readouterr().out
    assert "Watch-Daemon erkennt die Aenderung" not in output
    assert "Kein Watch-Daemon aktiv" in output
    assert "orchestrate watch" in output


def test_doctor_output_has_no_empty_lines_from_helpers(capsys, isolated_env):
    """A helper that prints must not be printed again by its caller."""
    doctor.run_doctor()
    output = capsys.readouterr().out

    assert "None" not in output
    assert "-> None" not in output


def test_doctor_names_an_install_command_for_every_missing_optional(capsys, isolated_env):
    """A missing piece without a repair command leaves the user stuck."""
    doctor.run_doctor()
    output = capsys.readouterr().out

    for binary in ("claude", "tmux", "jq"):
        assert f"'{binary}' nicht gefunden" in output
    assert "npm install -g @anthropic-ai/claude-code" in output
    # The hint has to be the command of the platform the doctor runs on.
    assert doctor._install_command("tmux") in output
    assert doctor._install_command("jq") in output
