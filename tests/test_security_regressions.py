"""Static security regressions: no secrets, no unsafe execution, safe subprocess use."""

import ast
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src"
PY_FILES = sorted(SRC.glob("*.py"))

SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{20,}"),
    re.compile(r"AIza[0-9A-Za-z_\-]{30,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"xox[baprs]-[A-Za-z0-9\-]{10,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
]

BINARY_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".pdf", ".zip", ".gz"}


def tracked_files():
    """All versioned-looking files (no .git, no venv, no caches)."""
    skip = {
        ".git",
        ".mypy_cache",
        ".nox",
        ".pytest_cache",
        ".ruff_cache",
        ".tox",
        ".venv",
        "__pycache__",
        "node_modules",
        "venv",
    }
    return [
        path
        for path in REPO.rglob("*")
        if path.is_file()
        and not any(part in skip for part in path.parts)
        and path.suffix.lower() not in BINARY_SUFFIXES
    ]


@pytest.mark.parametrize("pattern", SECRET_PATTERNS, ids=lambda p: p.pattern[:12])
def test_no_credentials_in_repo(pattern):
    offenders = []
    for path in tracked_files():
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for match in pattern.finditer(content):
            line = content[: match.start()].count("\n") + 1
            offenders.append(f"{path.relative_to(REPO)}:{line}")
    assert offenders == [], f"possible credential found: {offenders}"


def test_no_private_keys_in_repo():
    """An actual PEM block starts its line; the redaction regex does not."""
    for path in tracked_files():
        for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if line.strip().startswith("-----BEGIN") and "PRIVATE KEY" in line:
                pytest.fail(f"inline private key at {path.relative_to(REPO)}:{number}")


def test_no_local_user_paths():
    offenders = []
    for path in tracked_files():
        content = path.read_text(encoding="utf-8", errors="replace")
        for match in re.finditer(r"(C:\\Users\\|/home/[a-z0-9_-]+/|/Users/[A-Za-z0-9_-]+/)", content):
            offenders.append(f"{path.relative_to(REPO)}:{content[: match.start()].count(chr(10)) + 1}")
    assert offenders == []


def _call_name(node):
    if isinstance(node, ast.Attribute):
        return f"{_call_name(node.value)}.{node.attr}" if _call_name(node.value) else node.attr
    if isinstance(node, ast.Name):
        return node.id
    return ""


def test_no_unsafe_execution_primitives():
    forbidden = {
        "os.system",
        "os.popen",
        "eval",
        "exec",
        "pickle.load",
        "pickle.loads",
        "yaml.load",
        "subprocess.call",
        "subprocess.check_call",
        "subprocess.check_output",
    }
    offenders = []
    for path in PY_FILES:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = _call_name(node.func)
                if name in forbidden:
                    offenders.append(f"{path.name}:{node.lineno} uses {name}")
    assert offenders == []


def test_subprocess_run_always_has_timeout():
    offenders = []
    for path in PY_FILES:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and _call_name(node.func).endswith("subprocess.run"):
                keywords = {kw.arg for kw in node.keywords}
                if "timeout" not in keywords:
                    offenders.append(f"{path.name}:{node.lineno}")
                if any(
                    kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value
                    for kw in node.keywords
                ):
                    offenders.append(f"{path.name}:{node.lineno} shell=True")
    assert offenders == []


def test_subprocess_arguments_use_list_form():
    """`subprocess.run(cmd_string, ...)` would allow word splitting."""
    for path in PY_FILES:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and _call_name(node.func).endswith("subprocess.run"):
                first = node.args[0] if node.args else None
                assert not isinstance(first, ast.Constant) or not isinstance(first.value, str), (
                    f"{path.name}:{node.lineno} passes a string command"
                )


def test_gitignore_covers_secrets_and_environments():
    content = (REPO / ".gitignore").read_text(encoding="utf-8")
    for entry in (".env", ".venv/", "__pycache__/", "*.log"):
        assert entry in content


def test_requirements_has_no_network_dependency():
    content = (REPO / "requirements.txt").read_text(encoding="utf-8")
    active = [line for line in content.splitlines() if line.strip() and not line.strip().startswith("#")]
    assert active == []


def test_shell_scripts_do_not_use_eval_or_unquoted_cli_var():
    offenders = []
    for path in sorted(REPO.rglob("*.sh")):
        if ".git" in path.parts:
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            if re.search(r"(^|[;&|]\s*)eval\s", line):
                offenders.append(f"{path.name}:{number} eval")
            if re.search(r"timeout\s+\S+\s+\$CLAUDE_CODE_CMD", line):
                offenders.append(f"{path.name}:{number} unquoted command")
    assert offenders == []


def test_ralph_loop_library_files_exist():
    lib = REPO / "ralph-system" / "lib"
    assert (lib / "response_analyzer.sh").is_file()
    assert (lib / "circuit_breaker.sh").is_file()


def test_install_script_exists():
    assert (REPO / "ralph-system" / "install.sh").is_file()


def test_all_modules_import_without_side_effects(tmp_path, monkeypatch):
    """Importing a module must not create files in the working directory."""
    import importlib

    empty = tmp_path / "empty-cwd"
    empty.mkdir()
    monkeypatch.chdir(empty)
    monkeypatch.setenv("ORCHESTRATOR_MEMORY_DIR", str(tmp_path / "mem"))
    for module in ("orchestrator_config", "orchestrator_io", "orchestrator_plan",
                   "orchestrator_prompts", "orchestrator_templates", "orchestrator_cli_client",
                   "orchestrator_service", "orchestrator_session", "orchestrator_watch",
                   "orchestrator_daemon", "orchestrator_providers", "orchestrator_ui",
                   "gemini_orchestrator",
                   "memory_interface", "multi_provider_consolidator", "project_wizard"):
        importlib.import_module(module)
    assert list(empty.rglob("*")) == []
