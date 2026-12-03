"""Tests for the commit identity rewrite helper.

Each test builds a throwaway git repository in ``tmp_path``. No network, no
real repository, no user home directory is touched.
"""

from __future__ import annotations

import pathlib
import subprocess
import sys

import pytest

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import commit_identity as identity  # noqa: E402  (after sys.path setup)
import rewrite_commit_identity as cli  # noqa: E402  (after sys.path setup)

GOOD_NAME = "Repo Owner"
GOOD_EMAIL = "owner@users.noreply.github.com"
BAD_EMAIL = "private.mailbox@example.invalid"


def git(repo: pathlib.Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, check=True, text=True
    )
    return result.stdout.strip()


@pytest.fixture
def repo(tmp_path: pathlib.Path) -> pathlib.Path:
    """A git repository with one commit whose identity is not a noreply address."""
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "-c", "init.defaultBranch=main", "init", "-q")
    git(root, "config", "user.name", GOOD_NAME)
    git(root, "config", "user.email", BAD_EMAIL)
    git(root, "remote", "add", "origin", "https://github.com/example-owner/example-repo.git")
    (root / "README.md").write_text("hello\n", encoding="utf-8")
    git(root, "add", "README.md")
    git(root, "commit", "-q", "-m", "initial commit")
    return root


def test_list_commits_reads_identity_fields(repo: pathlib.Path) -> None:
    commits = identity.list_commits(repo, "", "HEAD")
    assert len(commits) == 1
    commit = commits[0]
    assert commit["author_email"] == BAD_EMAIL
    assert commit["committer_email"] == BAD_EMAIL
    assert commit["message"] == "initial commit"


def test_list_commits_of_empty_range_is_empty(repo: pathlib.Path) -> None:
    assert identity.list_commits(repo, "HEAD", "HEAD") == []


def test_needs_rewrite_detects_foreign_identity(repo: pathlib.Path) -> None:
    commit = identity.list_commits(repo, "", "HEAD")[0]
    assert identity.needs_rewrite(commit, GOOD_NAME, GOOD_EMAIL) is True
    assert identity.needs_rewrite(commit, GOOD_NAME, BAD_EMAIL) is False


def test_resolve_identity_prefers_override() -> None:
    assert identity.resolve_identity(pathlib.Path("."), "Someone <x@example.invalid>") == (
        "Someone",
        "x@example.invalid",
    )


def test_resolve_identity_uses_noreply_config(repo: pathlib.Path) -> None:
    git(repo, "config", "user.email", GOOD_EMAIL)
    assert identity.resolve_identity(repo) == (GOOD_NAME, GOOD_EMAIL)


def test_resolve_identity_falls_back_to_remote_owner(repo: pathlib.Path) -> None:
    git(repo, "config", "user.email", BAD_EMAIL)
    name, email = identity.resolve_identity(repo)
    assert email == "example-owner@users.noreply.github.com"
    assert name == "example-owner"


def test_resolve_identity_rejects_unparsable_override() -> None:
    with pytest.raises(identity.GitError):
        identity.parse_identity("no-angle-brackets")


def test_split_range_handles_zero_base() -> None:
    assert identity.split_range("0000..HEAD") == ("", "HEAD")
    assert identity.split_range("main..HEAD") == ("main", "HEAD")


def test_split_range_requires_two_dots() -> None:
    with pytest.raises(identity.GitError):
        identity.split_range("main")


def test_rewrite_range_preserves_tree_and_message(repo: pathlib.Path) -> None:
    before = git(repo, "rev-parse", "HEAD^{tree}")
    original_message = git(repo, "log", "-1", "--format=%B", "HEAD").strip()

    tip, mapping = identity.rewrite_range(repo, "", "HEAD", GOOD_NAME, GOOD_EMAIL)

    assert tip != git(repo, "rev-parse", "HEAD")
    assert git(repo, "rev-parse", f"{tip}^{{tree}}") == before
    assert git(repo, "log", "-1", "--format=%B", tip).strip() == original_message
    assert mapping


def test_rewrite_range_sets_approved_identity(repo: pathlib.Path) -> None:
    tip, _ = identity.rewrite_range(repo, "", "HEAD", GOOD_NAME, GOOD_EMAIL)
    identities = git(repo, "log", "-1", "--format=%an|%ae|%cn|%ce", tip)
    assert identities == f"{GOOD_NAME}|{GOOD_EMAIL}|{GOOD_NAME}|{GOOD_EMAIL}"


def test_rewrite_range_keeps_clean_commits_unchanged(repo: pathlib.Path) -> None:
    tip, _ = identity.rewrite_range(repo, "", "HEAD", GOOD_NAME, BAD_EMAIL)
    assert tip == git(repo, "rev-parse", "HEAD")


def test_cli_dry_run_creates_no_ref(repo: pathlib.Path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(cli, "REPO_ROOT", repo)
    exit_code = cli.main(["--range", "HEAD..HEAD"])
    assert exit_code == 0
    assert "Nothing to rewrite" in capsys.readouterr().out


def test_cli_dry_run_reports_offender_without_rewriting(repo: pathlib.Path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(cli, "REPO_ROOT", repo)
    exit_code = cli.main(["--range", "..HEAD"])
    output = capsys.readouterr().out
    assert exit_code == 0
    assert "Dry run" in output
    assert BAD_EMAIL in output
    assert git(repo, "for-each-ref", "refs/rewritten/") == ""


def test_cli_apply_writes_ref_and_keeps_content(repo: pathlib.Path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(cli, "REPO_ROOT", repo)
    before = git(repo, "rev-parse", "HEAD^{tree}")

    exit_code = cli.main(["--range", "..HEAD", "--apply", "--target-ref", "refs/rewritten/test"])

    assert exit_code == 0
    assert git(repo, "for-each-ref", "--format=%(refname)", "refs/rewritten/") == "refs/rewritten/test"
    assert git(repo, "rev-parse", "refs/rewritten/test^{tree}") == before
    assert BAD_EMAIL not in git(repo, "log", "--format=%ae", "refs/rewritten/test")
    assert "Hygiene check PASSED" in capsys.readouterr().out


def test_cli_apply_leaves_original_ref_untouched(repo: pathlib.Path, monkeypatch) -> None:
    monkeypatch.setattr(cli, "REPO_ROOT", repo)
    original = git(repo, "rev-parse", "HEAD")

    cli.main(["--range", "..HEAD", "--apply", "--target-ref", "refs/rewritten/test"])

    assert git(repo, "rev-parse", "HEAD") == original
