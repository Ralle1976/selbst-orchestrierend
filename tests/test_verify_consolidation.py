"""Tests for scripts/verify_consolidation.py.

Every test builds a throwaway git repository. Leak-shaped values are
assembled at runtime so that this file never matches the rules it tests.
"""

from __future__ import annotations

import pathlib
import subprocess
import sys

import pytest

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import verify_consolidation as gate  # noqa: E402  (after sys.path setup)

OWNER = "octocat"
NOREPLY = f"{OWNER}@users.noreply.github.com"
OUTSIDER = ("Dev", "dev@example.com")
PRIVATE_MAIL = f"{OWNER}@example.com"
CO_TRAILER = "Co-" + "Authored-By: Dev <dev@example.com>"


def _git(repo: pathlib.Path, *args: str, identity: tuple[str, str] = OUTSIDER) -> str:
    env = {
        "GIT_CONFIG_GLOBAL": str(repo / "gitconfig"),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": identity[0],
        "GIT_AUTHOR_EMAIL": identity[1],
        "GIT_COMMITTER_NAME": identity[0],
        "GIT_COMMITTER_EMAIL": identity[1],
        "PATH": "/usr/bin:/bin:/usr/local/bin",
        "HOME": str(repo),
    }
    (repo / "gitconfig").write_text("", encoding="utf-8")
    result = subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, env=env, check=False
    )
    if result.returncode != 0:
        raise AssertionError(f"git {args} failed: {result.stderr.strip()}")
    return result.stdout


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A git repository with one commit on a base branch."""
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "--quiet", "--initial-branch=main")
    (root / "README.md").write_text("base\n", encoding="utf-8")
    _git(root, "add", "README.md")
    _git(root, "commit", "--quiet", "-m", "base commit")
    monkeypatch.setattr(gate, "REPO_ROOT", root)
    return root


def _branch(repo: pathlib.Path, name: str, files: dict[str, str], identity=OUTSIDER) -> None:
    _git(repo, "checkout", "--quiet", "main")
    _git(repo, "checkout", "--quiet", "-b", name)
    for path, content in files.items():
        target = repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "--quiet", "-m", f"commit on {name}", identity=identity)


def test_split_range_requires_endpoints() -> None:
    assert gate.split_range("main..HEAD") == ("main", "HEAD")
    with pytest.raises(ValueError):
        gate.split_range("main")
    with pytest.raises(ValueError):
        gate.split_range("..HEAD")


def test_tree_conservation_passes_for_clean_merge(repo: pathlib.Path) -> None:
    _branch(repo, "feature", {"docs/guide.md": "guide\n"})
    ok, detail = gate.check_tree_conservation("main", "feature")
    assert ok, detail


def test_tree_conservation_detects_lost_files(repo: pathlib.Path) -> None:
    (repo / "CONTRIBUTING.md").write_text("rules\n", encoding="utf-8")
    _git(repo, "add", "CONTRIBUTING.md")
    _git(repo, "commit", "--quiet", "-m", "add contributing")
    _branch(repo, "feature", {"docs/guide.md": "guide\n"})
    # Rewind the branch tip to a tree without the base file, the way a
    # rewritten history does.
    _git(repo, "rm", "--quiet", "CONTRIBUTING.md")
    _git(repo, "commit", "--quiet", "-m", "drop contributing")

    ok, detail = gate.check_tree_conservation("main", "feature")
    assert not ok
    assert "CONTRIBUTING.md" in detail


def test_exec_bit_reports_script_without_bit(repo: pathlib.Path) -> None:
    (repo / "run.sh").write_text("#!/bin/sh\n", encoding="utf-8")
    _git(repo, "add", "run.sh")
    _git(repo, "commit", "--quiet", "-m", "add script")

    ok, detail = gate.check_exec_bits("main")
    assert not ok
    assert "run.sh" in detail
    assert "100644" in detail


def test_exec_bit_passes_for_executable_script(repo: pathlib.Path) -> None:
    (repo / "run.sh").write_text("#!/bin/sh\n", encoding="utf-8")
    _git(repo, "add", "run.sh")
    _git(repo, "commit", "--quiet", "-m", "add script")
    _git(repo, "update-index", "--chmod=+x", "run.sh")
    _git(repo, "commit", "--quiet", "-m", "mark script executable")

    ok, detail = gate.check_exec_bits("main")
    assert ok, detail


def test_identity_accepts_noreply_address(repo: pathlib.Path) -> None:
    _branch(repo, "feature", {"docs/guide.md": "guide\n"}, identity=(OWNER, NOREPLY))
    ok, detail = gate.check_identity("main", "feature")
    assert ok, detail


def test_identity_rejects_non_noreply_address(repo: pathlib.Path) -> None:
    _branch(repo, "feature", {"docs/guide.md": "guide\n"}, identity=("Dev", PRIVATE_MAIL))
    ok, detail = gate.check_identity("main", "feature")
    assert not ok
    assert "noreply" in detail
    assert PRIVATE_MAIL not in detail


def test_trailers_rejects_co_authored_by(repo: pathlib.Path) -> None:
    _branch(repo, "feature", {"docs/guide.md": "guide\n"})
    _git(repo, "commit", "--quiet", "--amend", "-m", f"commit\n\n{CO_TRAILER}")
    ok, detail = gate.check_trailers("main", "feature")
    assert not ok
    assert "Co-Authored-By" in detail


def test_trailers_accepts_a_plain_message(repo: pathlib.Path) -> None:
    _branch(repo, "feature", {"docs/guide.md": "guide\n"})
    ok, detail = gate.check_trailers("main", "feature")
    assert ok, detail


def test_rewrite_delta_detects_extra_path(repo: pathlib.Path) -> None:
    _branch(repo, "feature", {"docs/guide.md": "guide\n"})
    _branch(repo, "rewritten", {"docs/guide.md": "guide\n", "docs/extra.md": "extra\n"})
    ok, detail = gate.check_rewrite_delta("main..feature", "main..rewritten")
    assert not ok
    assert "docs/extra.md" in detail


def test_rewrite_delta_accepts_same_path_set(repo: pathlib.Path) -> None:
    _branch(repo, "feature", {"docs/guide.md": "guide\n"})
    _branch(repo, "rewritten", {"docs/guide.md": "guide\n"})
    ok, detail = gate.check_rewrite_delta("main..feature", "main..rewritten")
    assert ok, detail


def test_hygiene_check_is_skipped_without_a_checker(repo: pathlib.Path) -> None:
    ok, detail = gate.check_hygiene("main", "main")
    assert ok
    assert "skipped" in detail
