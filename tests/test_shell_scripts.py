"""Shell-level regression tests for the Ralph scripts.

Skipped automatically when no bash is available (e.g. plain Windows CI without
Git Bash). Everything runs offline against temporary directories.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
RALPH = REPO / "ralph-system"
BASH = shutil.which("bash")

pytestmark = pytest.mark.skipif(BASH is None, reason="bash not available")


def posix(path: Path) -> str:
    return str(path).replace("\\", "/")


def run_bash(args, cwd, extra_path=None, ralph_home=None, stdin=None, timeout=120, extra_env=None):
    """Run bash with a minimal, explicit environment (never the developer's)."""
    path_entries = []
    if extra_path:
        path_entries.append(posix(Path(extra_path)))
    path_entries.extend(["/usr/bin", "/bin", "/usr/local/bin"])
    env = {
        "PATH": ":".join(path_entries),
        "HOME": posix(cwd),
        "RALPH_HOME": posix(Path(ralph_home) if ralph_home else cwd),
    }
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [BASH, *args],
        cwd=posix(cwd),
        env=env,
        input=stdin,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


# --- circuit breaker -------------------------------------------------------
def test_circuit_breaker_trips_after_three_stalls(tmp_path):
    script = f"""
    set -e
    source "{posix(RALPH / 'lib' / 'circuit_breaker.sh')}"
    init_circuit_breaker
    should_halt_execution && echo "HALT-TOO-EARLY"
    record_loop_result 1 0 false 500 || true
    record_loop_result 2 0 false 500 || true
    if record_loop_result 3 0 false 500; then echo "NOT-TRIPPED"; fi
    should_halt_execution && echo "HALTED"
    reset_circuit_breaker "test"
    should_halt_execution && echo "HALT-AFTER-RESET" || echo "RESET-OK"
    """
    result = run_bash(["-c", script], tmp_path)
    assert "HALT-TOO-EARLY" not in result.stdout
    assert "NOT-TRIPPED" not in result.stdout
    assert "HALTED" in result.stdout
    assert "RESET-OK" in result.stdout
    assert (tmp_path / ".circuit_breaker_state").exists()


def test_circuit_breaker_resets_on_progress(tmp_path):
    script = f"""
    set -e
    source "{posix(RALPH / 'lib' / 'circuit_breaker.sh')}"
    init_circuit_breaker
    record_loop_result 1 0 false 500 || true
    record_loop_result 2 0 false 500 || true
    record_loop_result 3 4 false 500 || true
    should_halt_execution && echo "HALTED" || echo "OPEN-BLOCKED"
    """
    result = run_bash(["-c", script], tmp_path)
    assert "OPEN-BLOCKED" in result.stdout


def test_circuit_breaker_errors_trip_breaker(tmp_path):
    script = f"""
    set -e
    source "{posix(RALPH / 'lib' / 'circuit_breaker.sh')}"
    init_circuit_breaker
    record_loop_result 1 2 true 10 || true
    record_loop_result 2 2 true 10 || true
    if record_loop_result 3 2 true 10; then echo "NOT-TRIPPED"; fi
    show_circuit_status
    """
    result = run_bash(["-c", script], tmp_path)
    assert "NOT-TRIPPED" not in result.stdout
    assert "state:       OPEN" in result.stdout


def test_circuit_breaker_sanitises_non_numeric_counters(tmp_path):
    """A non-numeric counter must not reach the history JSON unquoted.

    The sanitising loop used to write into its own loop variable, so the raw
    value survived and landed unquoted in the JSON line.
    """
    script = f"""
    set -e
    source "{posix(RALPH / 'lib' / 'circuit_breaker.sh')}"
    init_circuit_breaker
    record_loop_result 1 abc false 500 || true
    """
    result = run_bash(["-c", script], tmp_path)
    assert result.returncode == 0, result.stderr
    history = (tmp_path / ".circuit_breaker_history").read_text(encoding="utf-8")
    record = json.loads(history.strip().splitlines()[-1])
    assert record["files_changed"] == 0
    assert record["output_length"] == 500


def test_circuit_breaker_handles_corrupt_state(tmp_path):
    (tmp_path / ".circuit_breaker_state").write_text("kaputt", encoding="utf-8")
    script = f"""
    set -e
    source "{posix(RALPH / 'lib' / 'circuit_breaker.sh')}"
    should_halt_execution && echo "HALTED" || echo "OK"
    """
    assert "OK" in run_bash(["-c", script], tmp_path).stdout


# --- response analyzer -----------------------------------------------------
def test_analyzer_detects_completion(tmp_path):
    (tmp_path / "out.log").write_text("All tests pass. Nothing left to do.", encoding="utf-8")
    script = f"""
    set -e
    source "{posix(RALPH / 'lib' / 'response_analyzer.sh')}"
    analyze_response out.log 1
    cat .response_analysis
    """
    result = run_bash(["-c", script], tmp_path)
    assert "done_signal=1" in result.stdout
    assert "completion=1" in result.stdout


def test_analyzer_detects_test_only_loop(tmp_path):
    (tmp_path / "out.log").write_text(
        "running pytest\nrunning pytest again\nall good\n", encoding="utf-8"
    )
    script = f"""
    set -e
    source "{posix(RALPH / 'lib' / 'response_analyzer.sh')}"
    analyze_response out.log 1
    cat .response_analysis
    """
    assert "test_only=1" in run_bash(["-c", script], tmp_path).stdout


def test_exit_signals_reset_on_progress(tmp_path):
    (tmp_path / "good.log").write_text("Implemented feature and all tests pass", encoding="utf-8")
    (tmp_path / "bad.log").write_text("running pytest\nrunning pytest\n", encoding="utf-8")
    script = f"""
    set -e
    source "{posix(RALPH / 'lib' / 'response_analyzer.sh')}"
    write_exit_signals 0 0 0
    analyze_response bad.log 1; update_exit_signals
    analyze_response bad.log 2; update_exit_signals
    echo "test=$(exit_signal_count test_only_loops)"
    analyze_response good.log 3; update_exit_signals
    echo "test_after=$(exit_signal_count test_only_loops)"
    echo "completion=$(exit_signal_count completion_indicators)"
    """
    out = run_bash(["-c", script], tmp_path).stdout
    assert "test=2" in out
    assert "test_after=0" in out
    assert "completion=1" in out


# --- ralph_loop.sh ---------------------------------------------------------
def test_loop_help_works(tmp_path):
    result = run_bash([posix(RALPH / "ralph_loop.sh"), "--help"], tmp_path)
    assert result.returncode == 0
    assert "Ralph Loop for Claude Code" in result.stdout


def test_loop_rejects_non_numeric_calls(tmp_path):
    result = run_bash([posix(RALPH / "ralph_loop.sh"), "--calls", "abc"], tmp_path)
    assert result.returncode == 1
    assert "positive integer" in result.stdout


def test_loop_rejects_missing_prompt(tmp_path):
    result = run_bash([posix(RALPH / "ralph_loop.sh"), "--prompt", ""], tmp_path)
    assert result.returncode == 1
    assert "requires a file name" in result.stdout


def test_loop_fails_cleanly_without_prompt_file(tmp_path):
    result = run_bash([posix(RALPH / "ralph_loop.sh")], tmp_path)
    assert result.returncode == 1
    assert "not found" in result.stdout


def test_loop_circuit_status(tmp_path):
    result = run_bash([posix(RALPH / "ralph_loop.sh"), "--circuit-status"], tmp_path)
    assert result.returncode == 0
    assert "Circuit breaker status" in result.stdout


def test_loop_runs_one_mocked_iteration(tmp_path):
    """Drive a full loop with a fake `claude` binary that completes the plan."""
    (tmp_path / "PROMPT.md").write_text("Baue etwas", encoding="utf-8")
    (tmp_path / "@fix_plan.md").write_text("# Task-Liste\n- [ ] Ein Task\n", encoding="utf-8")
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    fake_claude = fake_bin / "claude"
    fake_claude.write_text(
        "#!/bin/bash\n"
        'echo "Implemented the task"\n'
        "sed -i 's/- \\[ \\] Ein Task/- [x] Ein Task/' \"@fix_plan.md\"\n"
        'echo "work" > src_output.txt\n',
        encoding="utf-8",
    )
    fake_claude.chmod(0o755)
    # --calls 5 keeps the rate limiter out of the way; the completed plan ends the loop.
    result = run_bash(
        [posix(RALPH / "ralph_loop.sh"), "--calls", "5"],
        tmp_path,
        extra_path=fake_bin,
        timeout=90,
        extra_env={"RALPH_POLL_INTERVAL": "1"},
    )
    assert (tmp_path / "logs").is_dir()
    status = (tmp_path / "status.json").read_text(encoding="utf-8")
    assert '"completed"' in status or '"success"' in status
    assert "plan_complete" in result.stdout or "Graceful exit" in result.stdout
    assert "- [x] Ein Task" in (tmp_path / "@fix_plan.md").read_text(encoding="utf-8")


# --- setup / import / install ---------------------------------------------
def test_setup_rejects_existing_directory(tmp_path):
    (tmp_path / "demo").mkdir()
    result = run_bash([posix(RALPH / "setup.sh"), "demo"], tmp_path)
    assert result.returncode == 1
    assert "already exists" in result.stdout + result.stderr


@pytest.mark.parametrize("name", ["../evil", "/abs", "a b", "x" * 100, ""])
def test_setup_rejects_invalid_names(tmp_path, name):
    result = run_bash([posix(RALPH / "setup.sh"), name], tmp_path)
    assert result.returncode == 1


def test_setup_creates_project(tmp_path):
    home = tmp_path / "ralph-home"
    (home / "templates" / "specs").mkdir(parents=True)
    for name in ("PROMPT.md", "fix_plan.md", "AGENT.md"):
        (home / "templates" / name).write_text(f"# {name}", encoding="utf-8")
    (home / "templates" / "specs" / "spec.md").write_text("# spec", encoding="utf-8")
    result = run_bash([posix(RALPH / "setup.sh"), "demo"], tmp_path, ralph_home=home)
    assert result.returncode == 0, result.stdout + result.stderr
    project = tmp_path / "demo"
    assert (project / "PROMPT.md").exists()
    assert (project / "@fix_plan.md").exists()
    assert (project / "specs" / "spec.md").exists()


def test_setup_fails_without_templates(tmp_path):
    result = run_bash([posix(RALPH / "setup.sh"), "demo"], tmp_path, ralph_home=tmp_path / "leer")
    assert result.returncode == 1
    assert "templates not found" in result.stdout + result.stderr


@pytest.mark.parametrize("source", ["../../etc/passwd", "/etc/passwd", "~/secret.txt"])
def test_import_rejects_traversal(tmp_path, source):
    result = run_bash([posix(RALPH / "ralph_import.sh"), source], tmp_path)
    assert result.returncode == 1
    assert "relative path" in result.stdout or "does not exist" in result.stdout


def test_import_rejects_invalid_project_name(tmp_path):
    (tmp_path / "prd.md").write_text("# PRD", encoding="utf-8")
    result = run_bash([posix(RALPH / "ralph_import.sh"), "prd.md", "../evil"], tmp_path)
    assert result.returncode == 1
    assert "Invalid project name" in result.stdout


def test_import_help(tmp_path):
    result = run_bash([posix(RALPH / "ralph_import.sh"), "--help"], tmp_path)
    assert result.returncode == 0
    assert "Ralph Import" in result.stdout


def test_install_creates_wrappers(tmp_path):
    home = tmp_path / "ralph-home"
    bin_dir = tmp_path / "bin"
    result = run_bash([posix(RALPH / "install.sh"), "--home", posix(home), "--bin", posix(bin_dir)], tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (home / "ralph_loop.sh").exists()
    assert (home / "lib" / "circuit_breaker.sh").exists()
    assert (home / "templates" / "PROMPT.md").exists()
    for wrapper in ("ralph", "ralph-monitor", "ralph-setup", "ralph-import"):
        assert (bin_dir / wrapper).exists()


def test_install_is_idempotent(tmp_path):
    home = tmp_path / "ralph-home"
    bin_dir = tmp_path / "bin"
    args = [posix(RALPH / "install.sh"), "--home", posix(home), "--bin", posix(bin_dir)]
    assert run_bash(args, tmp_path).returncode == 0
    assert run_bash(args, tmp_path).returncode == 0


def test_install_escapes_quotes_in_the_wrapper_path(tmp_path):
    """A quote in the install path must not break the generated wrapper."""
    home = tmp_path / 'ralph"home'
    bin_dir = tmp_path / "bin"
    # The paths go through the environment: on Windows the MSYS runtime mangles
    # arguments that contain a quote and would swallow the next option.
    result = run_bash(
        [posix(RALPH / "install.sh")],
        tmp_path,
        extra_env={"RALPH_HOME": posix(home), "RALPH_BIN_DIR": posix(bin_dir)},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    wrapper = (bin_dir / "ralph").read_text(encoding="utf-8")
    assert '\\"' in wrapper
    # The wrapper still has to be valid bash.
    assert run_bash(["-n", posix(bin_dir / "ralph")], tmp_path).returncode == 0


def test_monitor_renders_dashboard(tmp_path):
    (tmp_path / "status.json").write_text('{"loop_count": 3, "status": "running"}', encoding="utf-8")
    # The monitor loops forever; `timeout` bounds it and its first frame is enough.
    result = run_bash(["-c", f'timeout 3 "{posix(RALPH / "ralph_monitor.sh")}"'], tmp_path, timeout=30)
    assert "RALPH MONITOR" in result.stdout


def test_claude_start_help(tmp_path):
    result = run_bash([posix(REPO / "scripts" / "claude_start.sh"), "--help"], tmp_path)
    assert result.returncode == 0
    assert "claude-start" in result.stdout.lower() or "Claude Multi-Agent" in result.stdout
