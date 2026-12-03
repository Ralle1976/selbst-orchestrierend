#!/usr/bin/env python3
"""Git history add-on for check_public_hygiene.py.

Covers what a working-tree scan cannot see:
- Commit metadata: the repository owner must commit from a GitHub noreply
  address (author, committer and sign-off trailers)
- Commit messages, checked with the same content rules as file contents
- --history: every blob reachable from any ref, including deleted files

Set HYGIENE_ALLOW_OWNER_EMAIL=1 to skip the noreply rule for the owner.
"""

from __future__ import annotations

import pathlib
import re
import subprocess
import sys
from typing import Iterator

import check_public_hygiene as rules

LOG_FORMAT = "%x00%H%x00%an <%ae>%x00%cn <%ce>%x00%B"
NOREPLY_EMAIL_RX = re.compile(r"@users\.noreply\.github\.com\s*>?\s*$", re.IGNORECASE)
IDENTITY_RX = re.compile(r"^(?P<name>.*?)\s*<(?P<email>[^<>]*)>\s*$")
GITHUB_REMOTE_RX = re.compile(r"github\.com[/:](?P<owner>[^/:]+)/", re.IGNORECASE)
TRAILER_RX = re.compile(
    r"^(?P<trailer>signed-off-by|co-authored-by):(?P<value>.+)$",
    re.IGNORECASE | re.MULTILINE,
)


def run_git(root: pathlib.Path, *args: str, stdin: bytes | None = None) -> bytes:
    try:
        return subprocess.run(
            ["git", *args], cwd=root, input=stdin, capture_output=True, check=True
        ).stdout
    except subprocess.CalledProcessError as error:
        stderr = error.stderr.decode("utf-8", errors="replace").strip()
        print(f"ERROR: git {' '.join(args)} failed: {stderr}", file=sys.stderr)
        sys.exit(2)


def normalise_range(rev_range: str) -> str:
    """A zero "before" SHA (newly created branch) means: check everything up to the tip."""
    before, sep, after = rev_range.partition("..")
    if sep and before and set(before) == {"0"}:
        return after.lstrip(".")
    return rev_range


def list_commits(root: pathlib.Path, rev_range: str) -> list[tuple[str, str, str, str]]:
    """Return (sha, author, committer, message) for every commit in ``rev_range``."""
    listing = run_git(root, "log", f"--format={LOG_FORMAT}", normalise_range(rev_range))
    fields = listing.decode("utf-8", errors="replace").split("\0")[1:]
    return [tuple(fields[i : i + 4]) for i in range(0, len(fields) - 3, 4)]


def repo_owner(root: pathlib.Path) -> str:
    """GitHub login that owns this repository, derived from the origin URL."""
    try:
        url = subprocess.run(
            ["git", "remote", "get-url", "origin"], cwd=root, capture_output=True, check=True
        ).stdout.decode("utf-8", errors="replace")
    except subprocess.CalledProcessError:
        return ""
    match = GITHUB_REMOTE_RX.search(url)
    return match.group("owner") if match else ""


def uses_private_email(identity: str, owner: str) -> bool:
    """True when an identity belongs to the repository owner but is not a noreply address."""
    match = IDENTITY_RX.match(identity.strip())
    if not match or match.group("name").strip().lower() != owner.lower():
        return False
    return not NOREPLY_EMAIL_RX.search(match.group("email"))


def check_commit(
    sha: str,
    author: str,
    committer: str,
    message: str,
    owner: str,
    extra_rules: list[tuple[str, re.Pattern[str]]],
) -> list[str]:
    label = f"commit {sha[:9]}"
    findings = rules.check_text(label, message, extra_rules)
    identities = [("author", author), ("committer", committer)]
    identities += [
        (match.group("trailer").lower(), match.group("value"))
        for match in TRAILER_RX.finditer(message)
    ]
    for role, identity in identities:
        if owner and uses_private_email(identity, owner):
            findings.append(
                f"{label}: {role} identity of the repository owner "
                "is not a GitHub noreply address"
            )
        for rule_name, rx in extra_rules:
            if rx.search(identity):
                findings.append(f"{label}: {role} identity matched {rule_name}")
    return findings


def check_commits(
    root: pathlib.Path,
    rev_range: str,
    extra_rules: list[tuple[str, re.Pattern[str]]],
) -> tuple[list[str], int]:
    owner = "" if rules.ALLOW_OWNER_EMAIL else repo_owner(root)
    commits = list_commits(root, rev_range)
    findings: list[str] = []
    for sha, author, committer, message in commits:
        findings.extend(check_commit(sha, author, committer, message, owner, extra_rules))
    return findings, len(commits)


def list_blobs(root: pathlib.Path) -> dict[str, str]:
    """Map every blob reachable from any ref to one path it appeared under."""
    paths: dict[str, str] = {}
    listing = run_git(root, "rev-list", "--all", "--objects").decode(
        "utf-8", errors="replace"
    )
    for line in listing.splitlines():
        sha, _, path = line.partition(" ")
        if path:
            paths.setdefault(sha, path)
    if not paths:
        return {}
    request = "".join(f"{sha}\n" for sha in paths).encode()
    kinds = run_git(root, "cat-file", "--batch-check", stdin=request)
    blobs: dict[str, str] = {}
    for entry in kinds.decode().splitlines():
        sha, kind, _size = entry.split()
        if kind == "blob":
            blobs[sha] = paths[sha]
    return blobs


def iter_blobs(root: pathlib.Path, shas: list[str]) -> Iterator[tuple[str, bytes]]:
    """Stream blob contents from one long-lived ``git cat-file --batch`` process."""
    with subprocess.Popen(
        ["git", "cat-file", "--batch"], cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as proc:
        if proc.stdin is None or proc.stdout is None:
            raise RuntimeError("git cat-file did not expose its pipes")
        for sha in shas:
            proc.stdin.write(f"{sha}\n".encode())
            proc.stdin.flush()
            obj_sha, _kind, size = proc.stdout.readline().split()
            body = proc.stdout.read(int(size))
            proc.stdout.read(1)
            yield obj_sha.decode(), body


def check_history(
    root: pathlib.Path,
    extra_rules: list[tuple[str, re.Pattern[str]]],
) -> tuple[list[str], int, int]:
    """Check every commit and blob reachable from any ref."""
    findings, commits = check_commits(root, "--all", extra_rules)
    blobs = list_blobs(root)
    for sha, body in iter_blobs(root, list(blobs)):
        if b"\0" in body[:8000]:
            continue
        path = blobs[sha]
        label = f"{sha[:9]}:{path}"
        findings.extend(rules.check_filename(label, pathlib.PurePosixPath(path)))
        findings.extend(
            rules.check_text(label, body.decode("utf-8", errors="ignore"), extra_rules)
        )
    return findings, commits, len(blobs)
