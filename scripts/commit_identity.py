#!/usr/bin/env python3
"""Git plumbing for rewriting commit author/committer identities.

Only the identity metadata is changed. Tree, message, dates and file contents
stay byte-identical, so the rewritten history is interchangeable with the
original one - only the author/committer fields differ.

Used by ``rewrite_commit_identity.py``; kept separate so the git mechanics can
be tested without touching the command line surface.
"""

from __future__ import annotations

import os
import pathlib
import re
import subprocess
import sys

NOREPLY_RX = re.compile(r"@users\.noreply\.github\.com\s*>?\s*$", re.IGNORECASE)
IDENTITY_RX = re.compile(r"^(?P<name>.*?)\s*<(?P<email>[^<>]*)>\s*$")
OWNER_RX = re.compile(r"github\.com[/:](?P<owner>[^/:]+)/", re.IGNORECASE)
LOG_FORMAT = "%x00%H%x00%an%x00%ae%x00%cn%x00%ce%x00%at%x00%ct%x00%P%x00%B"
FIELD_COUNT = 9


class GitError(RuntimeError):
    """A git invocation failed."""


def run_git(root: pathlib.Path, *args: str) -> bytes:
    try:
        return subprocess.run(
            ["git", *args], cwd=root, capture_output=True, check=True
        ).stdout
    except subprocess.CalledProcessError as error:
        stderr = error.stderr.decode("utf-8", errors="replace").strip()
        raise GitError(f"git {' '.join(args)} failed: {stderr}") from error


def split_range(rev_range: str) -> tuple[str, str]:
    """Split ``base..head`` into its two parts. An all-zero base means "everything"."""
    before, separator, after = rev_range.partition("..")
    if not separator:
        raise GitError("range must use the form <base>..<head>")
    if before and set(before) == {"0"}:
        before = ""
    return before, after


def list_commits(root: pathlib.Path, base: str, head: str) -> list[dict[str, str]]:
    """Return the commits of ``base..head``, oldest first."""
    revision = f"{base}..{head}" if base else head
    raw = run_git(root, "log", "--reverse", f"--format={LOG_FORMAT}", revision)
    fields = raw.decode("utf-8", errors="replace").split("\0")[1:]
    commits = []
    for index in range(0, len(fields) - FIELD_COUNT + 1, FIELD_COUNT):
        sha, an, ae, cn, ce, at, ct, parents, message = fields[index : index + FIELD_COUNT]
        commits.append(
            {
                "sha": sha,
                "author_name": an,
                "author_email": ae,
                "committer_name": cn,
                "committer_email": ce,
                "author_date": at,
                "committer_date": ct,
                "parents": parents.strip(),
                "message": message.strip("\n"),
            }
        )
    return commits


def parse_identity(raw: str) -> tuple[str, str]:
    match = IDENTITY_RX.match(raw.strip())
    if not match:
        raise GitError(f"could not parse identity {raw!r}; use the form 'Name <email>'")
    return match.group("name").strip(), match.group("email").strip()


def repo_owner(root: pathlib.Path) -> str:
    """GitHub login that owns the repository, derived from the origin URL."""
    try:
        url = subprocess.run(
            ["git", "remote", "get-url", "origin"],
            cwd=root,
            capture_output=True,
            check=True,
        ).stdout.decode("utf-8", errors="replace")
    except subprocess.CalledProcessError:
        return ""
    match = OWNER_RX.search(url)
    return match.group("owner") if match else ""


def resolve_identity(root: pathlib.Path, override: str = "") -> tuple[str, str]:
    """Pick the identity to write.

    Preference order: explicit override, then the repository's own git config
    when it already uses a noreply address, then a noreply address derived from
    the GitHub owner of the origin remote.
    """
    if override:
        return parse_identity(override)

    try:
        name = run_git(root, "config", "--get", "user.name").decode().strip()
        email = run_git(root, "config", "--get", "user.email").decode().strip()
    except GitError:
        name = email = ""
    if name and email and NOREPLY_RX.search(email):
        return name, email

    owner = repo_owner(root)
    if owner:
        return owner, f"{owner}@users.noreply.github.com"
    raise GitError("could not derive an identity; pass --identity 'Name <email>'")


def needs_rewrite(commit: dict[str, str], name: str, email: str) -> bool:
    """True when the commit's identity differs from the approved one."""
    return (
        commit["author_email"] != email
        or commit["committer_email"] != email
        or commit["author_name"] != name
        or commit["committer_name"] != name
    )


def rewrite_commit(
    root: pathlib.Path,
    commit: dict[str, str],
    parent: str,
    name: str,
    email: str,
) -> str:
    """Recreate a commit with the approved identity, keeping tree and message."""
    tree = run_git(root, "rev-parse", f"{commit['sha']}^{{tree}}").decode().strip()
    args = ["commit-tree", tree, "-m", commit["message"]]
    if parent:
        args[1:1] = ["-p", parent]
    env = {
        "GIT_AUTHOR_NAME": name,
        "GIT_AUTHOR_EMAIL": email,
        "GIT_AUTHOR_DATE": f"@{commit['author_date']}",
        "GIT_COMMITTER_NAME": name,
        "GIT_COMMITTER_EMAIL": email,
        "GIT_COMMITTER_DATE": f"@{commit['committer_date']}",
    }
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=root,
            capture_output=True,
            check=True,
            env={**os.environ, **env},
        )
    except subprocess.CalledProcessError as error:
        stderr = error.stderr.decode("utf-8", errors="replace").strip()
        raise GitError(f"git commit-tree failed: {stderr}") from error
    return result.stdout.decode().strip()


def rewrite_range(
    root: pathlib.Path,
    base: str,
    head: str,
    name: str,
    email: str,
) -> tuple[str, dict[str, str]]:
    """Rebuild ``base..head`` with the approved identity.

    Returns the new tip SHA and a mapping of old SHA to new SHA. Commits that
    already carry the approved identity are reused unless their parent changed.
    """
    commits = list_commits(root, base, head)
    parent = base
    if not parent:
        # No base: continue from the first commit's own parent, which is empty
        # for a root commit.
        first = commits[0]
        parent = first["parents"].split()[0] if first["parents"] else ""

    mapping: dict[str, str] = {}
    for commit in commits:
        old_parent = commit["parents"].split()[0] if commit["parents"] else ""
        new_parent = mapping.get(old_parent, parent) if old_parent else ""
        if needs_rewrite(commit, name, email) or old_parent != new_parent:
            new_sha = rewrite_commit(root, commit, new_parent, name, email)
            mapping[commit["sha"]] = new_sha
        else:
            new_sha = commit["sha"]
        parent = new_sha
    return parent, mapping


def run_hygiene_check(root: pathlib.Path, revision: str) -> tuple[bool, str]:
    """Run the repository's own hygiene checker over a revision range."""
    checker = root / "scripts" / "check_public_hygiene.py"
    if not checker.exists():
        return True, "hygiene checker not present in this tree - check skipped"
    result = subprocess.run(
        [sys.executable, str(checker), "--commits", revision],
        cwd=root,
        capture_output=True,
    )
    output = (result.stdout + result.stderr).decode("utf-8", errors="replace").strip()
    return result.returncode == 0, output
