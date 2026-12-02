"""Tests for scripts/check_public_hygiene.py and its git history add-on.

Every test works on a throwaway directory or git repository. Leak-shaped
values are assembled at runtime so that this file never matches the rules
it tests.
"""

from __future__ import annotations

import pathlib
import subprocess
import sys

import pytest

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import check_public_hygiene as hygiene  # noqa: E402  (after sys.path setup)
import hygiene_history as history  # noqa: E402

OWNER = "octocat"
ORIGIN = f"https://github.com/{OWNER}/demo.git"
NOREPLY = f"{OWNER}@users.noreply.github.com"
PRIVATE_MAIL = f"{OWNER}@example.com"
OUTSIDER = ("Dev", "dev@example.com")
TOKEN = "gh" + "p_" + "A" * 36
KEY_BLOCK = "-" * 5 + "BEGIN " + "RSA " + "PRIVATE KEY" + "-" * 5
USER_PATH = "C:" + "\\Users\\" + "alice"
HOME_PATH = "/" + "home/" + "bob"
PRIVATE_IP = ".".join(["192", "168", "1", "42"])
CO_TRAILER = "Co-" + "Authored-By: Dev <dev@example.com>"


@pytest.fixture(autouse=True)
def hermetic_git(monkeypatch, tmp_path):
    """Hide the developer's git config and identity from every test."""
    empty_config = tmp_path / "gitconfig"
    empty_config.write_bytes(b"")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty_config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for key in (
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_AUTHOR_NAME",
        "GIT_AUTHOR_EMAIL",
        "GIT_COMMITTER_NAME",
        "GIT_COMMITTER_EMAIL",
    ):
        monkeypatch.delenv(key, raising=False)


def git(repo: pathlib.Path, *args: str, identity: tuple[str, str] = OUTSIDER) -> str:
    name, email = identity
    proc = subprocess.run(
        ["git", "-c", f"user.name={name}", "-c", f"user.email={email}", "-c", "commit.gpgsign=false", *args],
        cwd=repo,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


def write(root: pathlib.Path, rel: str, text: str) -> None:
    """Write LF content regardless of the platform's newline convention."""
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def commit(repo: pathlib.Path, rel: str, text: str, message: str, identity=OUTSIDER) -> str:
    write(repo, rel, text)
    git(repo, "add", "-A", identity=identity)
    git(repo, "commit", "-m", message, identity=identity)
    return git(repo, "rev-parse", "HEAD", identity=identity).strip()


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "tree"
    root.mkdir()
    return root


@pytest.fixture
def repo(tmp_path):
    path = tmp_path / "repo"
    path.mkdir()
    git(path, "init")
    git(path, "remote", "add", "origin", ORIGIN)
    return path


def test_clean_working_tree_passes(tree, monkeypatch, capsys):
    write(tree, "docs/README.md", "# demo\n")
    monkeypatch.setattr(hygiene, "REPO_ROOT", tree)

    assert hygiene.main([]) == 0
    assert capsys.readouterr().out.strip() == "Hygiene check PASSED: 0 findings across 1 file(s)."


@pytest.mark.parametrize(
    ("rel", "text", "finding"),
    [
        ("notes.md", f"token {TOKEN}\n", "potential secret (github-token)"),
        ("notes.md", f"key {KEY_BLOCK}\n", "potential secret (private-key-block)"),
        ("notes.md", f"path {USER_PATH}\n", "absolute Windows user path"),
        ("notes.md", f"path {HOME_PATH}\n", "absolute Linux home path"),
        ("notes.md", f"host {PRIVATE_IP}\n", "non-example private IPv4 address"),
        ("notes.md", f"{CO_TRAILER}\n", "commit trailer artifact"),
        (".env", "THEMES=dark\n", "forbidden environment file"),
    ],
)
def test_working_tree_findings_fail(tree, monkeypatch, capsys, rel, text, finding):
    write(tree, rel, text)
    monkeypatch.setattr(hygiene, "REPO_ROOT", tree)

    assert hygiene.main([]) == 1
    assert finding in capsys.readouterr().err


def test_owner_identity_must_be_noreply(repo, monkeypatch):
    private = commit(repo, "a.md", "a\n", "private address", (OWNER, PRIVATE_MAIL))
    commit(repo, "b.md", "b\n", "noreply address", (OWNER, NOREPLY))
    commit(repo, "c.md", "c\n", "someone else", OUTSIDER)

    findings, count = history.check_commits(repo, "HEAD", [])
    assert count == 3
    assert findings == [
        f"commit {private[:9]}: author identity of the repository owner is not a GitHub noreply address",
        f"commit {private[:9]}: committer identity of the repository owner is not a GitHub noreply address",
    ]

    monkeypatch.setattr(hygiene, "ALLOW_OWNER_EMAIL", True)
    assert history.check_commits(repo, "HEAD", []) == ([], 3)


def test_commit_messages_are_checked(repo):
    message = f"Add notes\n\npath: {USER_PATH}\n{CO_TRAILER}\n"
    sha = commit(repo, "notes.md", "notes\n", message)

    assert history.check_commits(repo, "HEAD", []) == (
        [
            f"commit {sha[:9]}:3: absolute Windows user path",
            f"commit {sha[:9]}:4: commit trailer artifact",
        ],
        1,
    )


def test_signoff_trailer_identity_is_checked(repo):
    private = commit(repo, "a.md", "a\n", f"Add a\n\nSigned-off-by: {OWNER} <{PRIVATE_MAIL}>\n", (OWNER, NOREPLY))
    noreply = commit(repo, "b.md", "b\n", f"Add b\n\nSigned-off-by: {OWNER} <{NOREPLY}>\n", (OWNER, NOREPLY))

    assert history.check_commits(repo, "HEAD", [])[0] == [
        f"commit {private[:9]}: signed-off-by identity of the repository owner is not a GitHub noreply address"
    ]
    assert history.check_commits(repo, f"{private}..{noreply}", []) == ([], 1)


def test_range_limits_the_checked_commits(repo):
    leaky = commit(repo, "a.md", "a\n", f"path {USER_PATH}", (OWNER, NOREPLY))
    commit(repo, "b.md", "b\n", "clean", (OWNER, NOREPLY))
    everything = ([f"commit {leaky[:9]}:1: absolute Windows user path"], 2)

    assert history.check_commits(repo, "HEAD~1..HEAD", []) == ([], 1)
    assert history.check_commits(repo, "HEAD", []) == everything
    # A zero "before" SHA (newly pushed branch) means everything up to the tip.
    assert history.check_commits(repo, f"{'0' * 40}..HEAD", []) == everything


def test_history_includes_deleted_files(repo):
    commit(repo, "notes.md", f"token {TOKEN}\n", "add notes")
    deleted = git(repo, "rev-parse", "HEAD:notes.md").strip()
    git(repo, "rm", "-q", "notes.md")
    commit(repo, "README.md", "# demo\n", "replace notes")

    findings, commits, blobs = history.check_history(repo, [])
    assert (commits, blobs) == (2, 2)
    assert findings == [f"{deleted[:9]}:notes.md:1: potential secret (github-token)"]


def test_history_skips_binary_blobs(repo):
    commit(repo, "image.dat", f"\x00 {TOKEN}\n", "add image")

    assert history.check_history(repo, []) == ([], 1, 1)


def test_main_counts_history_and_commit_range(repo, monkeypatch, capsys):
    commit(repo, "notes.md", "notes\n", "clean", (OWNER, NOREPLY))
    monkeypatch.setattr(hygiene, "REPO_ROOT", repo)

    assert hygiene.main(["--commits", "HEAD"]) == 0
    out = capsys.readouterr().out.strip()
    assert out == "Hygiene check PASSED: 0 findings across 1 file(s) and 1 commit(s)."

    assert hygiene.main(["--history"]) == 0
    out = capsys.readouterr().out.strip()
    assert out == "Hygiene check PASSED: 0 findings across 1 file(s), 1 commit(s) and 1 blob(s) in history."


def test_main_fails_on_private_owner_identity(repo, monkeypatch, capsys):
    commit(repo, "notes.md", "notes\n", "clean", (OWNER, PRIVATE_MAIL))
    monkeypatch.setattr(hygiene, "REPO_ROOT", repo)

    assert hygiene.main(["--history"]) == 1
    err = capsys.readouterr().err
    assert "Hygiene check FAILED with 2 finding(s):" in err
    assert PRIVATE_MAIL not in err


def test_extra_denylist_applies_to_history(repo, tmp_path, monkeypatch):
    denylist = tmp_path / "denylist.txt"
    denylist.write_bytes(b"internal-corp-host\n")
    monkeypatch.setenv("HYGIENE_EXTRA_DENYLIST_FILE", str(denylist))
    sha = commit(repo, "notes.md", "server internal-corp-host\n", "point at internal-corp-host")
    blob = git(repo, "rev-parse", "HEAD:notes.md").strip()
    extra_rules = hygiene.load_extra_denylist()

    findings, _ = history.check_commits(repo, "HEAD", extra_rules)
    assert findings == [f"commit {sha[:9]}:1: matched extra-denylist:1"]
    history_findings, _, _ = history.check_history(repo, extra_rules)
    assert history_findings == [
        f"commit {sha[:9]}:1: matched extra-denylist:1",
        f"{blob[:9]}:notes.md:1: matched extra-denylist:1",
    ]
