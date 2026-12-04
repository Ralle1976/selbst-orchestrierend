"""End-to-end CLI tests - real subprocesses, but a Python stand-in for `node`.

No network, no real LLM: the fake "node" binary is this interpreter and the
fake CLI wrapper is a small Python script that echoes a canned JSON answer.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
ORCHESTRATOR = REPO / "src" / "gemini_orchestrator.py"
MEMORY_CLI = REPO / "src" / "memory_interface.py"

FAKE_CLI_SCRIPT = '''import json, sys

payload = json.loads(sys.stdin.read() or "{}")
prompt = payload.get("prompt", "")
if "PROMPT_MD_START" in prompt:
    print(json.dumps({"success": True, "output": (
        "---PROMPT_MD_START---\\n# CLI Projekt\\n\\n## Ziel\\nDemo\\n---PROMPT_MD_END---\\n"
        "---FIX_PLAN_START---\\n# Task-Liste\\n\\n## Phase 1\\n- [ ] CLI Task\\n---FIX_PLAN_END---"
    )}))
elif "blockiert" in prompt:
    print(json.dumps({"success": True, "output": "Loesung: Logs pruefen"}))
else:
    print(json.dumps({"success": True, "output": "Antwort auf: " + prompt[:40]}))
'''


@pytest.fixture
def cli_env(isolated_env):
    cli_file = isolated_env["cli_dir"] / "gemini-cli"
    cli_file.write_text(FAKE_CLI_SCRIPT, encoding="utf-8")
    env = dict(os.environ)
    env.update({
        "ORCHESTRATOR_MEMORY_DIR": str(isolated_env["memory"]),
        "ORCHESTRATOR_CLI_DIR": str(isolated_env["cli_dir"]),
        # "node" is replaced by this interpreter; the CLI wrapper is Python.
        "ORCHESTRATOR_NODE_BIN": sys.executable,
        "PYTHONIOENCODING": "utf-8",
    })
    for stale in ("CLAUDE_CODE_SESSION", "CLAUDE_CONVERSATION_ID"):
        env.pop(stale, None)
    return {"env": env, "work": isolated_env["work"]}


def run_cli(script, args, cwd, env):
    return subprocess.run(
        [sys.executable, str(script), *args],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )


def test_add_creates_plan(cli_env):
    result = run_cli(ORCHESTRATOR, ["add", "Neue Aufgabe"], cli_env["work"], cli_env["env"])
    assert result.returncode == 0, result.stderr
    assert "- [ ] Neue Aufgabe (Prioritaet: NEU)" in (cli_env["work"] / "@fix_plan.md").read_text(encoding="utf-8")


def test_add_requires_argument(cli_env):
    result = run_cli(ORCHESTRATOR, ["add"], cli_env["work"], cli_env["env"])
    assert result.returncode == 2
    assert "add benoetigt" in result.stderr


def test_unknown_command_fails(cli_env):
    result = run_cli(ORCHESTRATOR, ["quatsch"], cli_env["work"], cli_env["env"])
    assert result.returncode == 1
    assert "Unbekannter Befehl" in result.stderr


def test_hint_without_file(cli_env):
    result = run_cli(ORCHESTRATOR, ["hint"], cli_env["work"], cli_env["env"])
    assert result.returncode == 0
    assert "Keine Hints" in result.stdout


def test_watch_status_without_daemon(cli_env):
    result = run_cli(ORCHESTRATOR, ["watch", "--status"], cli_env["work"], cli_env["env"])
    assert result.returncode == 1
    assert result.stdout.strip() == ""


def test_init_end_to_end_with_fake_llm(cli_env):
    result = run_cli(ORCHESTRATOR, ["init", "Baue eine Demo"], cli_env["work"], cli_env["env"])
    assert result.returncode == 0, result.stderr + result.stdout
    assert "# CLI Projekt" in (cli_env["work"] / "PROMPT.md").read_text(encoding="utf-8")
    assert "- [ ] CLI Task" in (cli_env["work"] / "@fix_plan.md").read_text(encoding="utf-8")


def test_init_fails_without_cli_wrapper(cli_env, tmp_path):
    env = dict(cli_env["env"])
    env["ORCHESTRATOR_CLI_DIR"] = str(tmp_path / "leer")
    result = run_cli(ORCHESTRATOR, ["init", "x"], cli_env["work"], env)
    assert result.returncode == 1
    assert "[FEHLT]" in result.stderr


def test_stuck_uses_llm(cli_env):
    result = run_cli(ORCHESTRATOR, ["stuck", "ist blockiert"], cli_env["work"], cli_env["env"])
    assert result.returncode == 0
    assert "Loesung: Logs pruefen" in result.stdout


def test_analyze_works_without_plan(cli_env):
    result = run_cli(ORCHESTRATOR, ["analyze"], cli_env["work"], cli_env["env"])
    assert result.returncode == 0
    assert "ANALYSE" in result.stdout


def test_summary_persists_in_memory_dir(cli_env):
    result = run_cli(ORCHESTRATOR, ["summary"], cli_env["work"], cli_env["env"])
    assert result.returncode == 0
    summaries = Path(cli_env["env"]["ORCHESTRATOR_MEMORY_DIR"]) / "summaries.json"
    assert summaries.exists()


def test_add_handles_umlauts(cli_env):
    result = run_cli(ORCHESTRATOR, ["add", "Prüfe Größe & Maße"], cli_env["work"], cli_env["env"])
    assert result.returncode == 0
    assert "Prüfe Größe" in (cli_env["work"] / "@fix_plan.md").read_text(encoding="utf-8")


def test_memory_cli_status(cli_env):
    result = run_cli(MEMORY_CLI, ["status"], cli_env["work"], cli_env["env"])
    assert result.returncode == 0
    assert json.loads(result.stdout)["knowledge_keys"] == 0


def test_memory_cli_rejects_bad_budget(cli_env):
    result = run_cli(MEMORY_CLI, ["context", "abc"], cli_env["work"], cli_env["env"])
    assert result.returncode == 2
    assert "max_tokens" in result.stderr


@pytest.mark.skipif(shutil.which("bash") is None, reason="bash not available")
def test_cli_help_lists_new_commands(cli_env):
    result = run_cli(ORCHESTRATOR, ["--help"], cli_env["work"], cli_env["env"])
    assert result.returncode == 0
    assert "add" in result.stdout
    assert "watch" in result.stdout
