"""Shared fixtures: hermetic memory dir, isolated working directory, no network."""

import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import orchestrator_config as config  # noqa: E402  (after sys.path setup)


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    """Every test runs in its own CWD and memory dir; never touches the real home."""
    work = tmp_path / "project"
    memory = tmp_path / "memory"
    cli_dir = tmp_path / "cli"
    for path in (work, memory, cli_dir):
        path.mkdir(parents=True, exist_ok=True)

    monkeypatch.chdir(work)
    monkeypatch.setenv("ORCHESTRATOR_MEMORY_DIR", str(memory))
    monkeypatch.setenv("ORCHESTRATOR_CLI_DIR", str(cli_dir))
    monkeypatch.setenv("ORCHESTRATOR_NODE_BIN", "node")
    monkeypatch.setenv("ORCHESTRATOR_WATCH_INTERVAL", "0")
    monkeypatch.setenv("ORCHESTRATOR_STALL_THRESHOLD", "1")
    monkeypatch.setenv("ORCHESTRATOR_MAX_WATCH_ITERATIONS", "0")
    monkeypatch.delenv("CLAUDE_CODE_SESSION", raising=False)
    monkeypatch.delenv("CLAUDE_CONVERSATION_ID", raising=False)
    return {"work": work, "memory": memory, "cli_dir": cli_dir}


@pytest.fixture
def work(isolated_env):
    return isolated_env["work"]


@pytest.fixture
def memory(isolated_env):
    return isolated_env["memory"]


@pytest.fixture
def fake_cli(isolated_env):
    """Create a fake CLI wrapper file and return its path (never executed)."""
    cli = isolated_env["cli_dir"] / config.GEMINI_CLI_NAME
    cli.write_text("#!/usr/bin/env node\n", encoding="utf-8")
    return cli
