#!/usr/bin/env python3
"""Pre-merge gate for branch consolidation.

Checks a candidate merge state against a base branch before it is merged:

  tree-conservation  no tracked file of the base disappears in the candidate
  exec-bit           every tracked shell script carries the executable bit
  identity           commits added by the candidate use a GitHub noreply identity
  trailers           commits added by the candidate carry no Co-Authored-By trailer
  hygiene            the repository's own hygiene checker passes for the range
  rewrite-delta      a rewritten history keeps the original tree delta

Exit code is 0 when every selected check passes, 1 otherwise.
Findings never contain addresses, tokens or absolute local paths.

Usage:
  python scripts/verify_consolidation.py --base origin/main --candidate <ref>
  python scripts/verify_consolidation.py --base origin/main --candidate <ref> \
      --original-range <base>..<head> --rewritten-range <base>..<head>
"""

from __future__ import annotations

import argparse
import pathlib
import re
import subprocess
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent

NOREPLY_EMAIL_RX = re.compile(r"@users\.noreply\.github\.com\s*>?\s*$", re.IGNORECASE)
CO_AUTHORED_BY_RX = re.compile(r"^\s*Co-Authored-By:", re.IGNORECASE | re.MULTILINE)


class GitError(RuntimeError):
    """A git invocation failed."""


def git(*args: str) -> str:
    """Run git in the repository and return stdout."""
    result = subprocess.run(
        ["git", *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode != 0:
        raise GitError(result.stderr.strip() or f"git {' '.join(args)} failed")
    return result.stdout


def split_range(spec: str) -> tuple[str, str]:
    """Split ``base..head`` into its two endpoints."""
    if ".." not in spec:
        raise ValueError(f"range must be <base>..<head>: {spec}")
    base, head = spec.split("..", 1)
    if not base or not head:
        raise ValueError(f"range must be <base>..<head>: {spec}")
    return base, head


def tracked_files(revision: str) -> set[str]:
    """Return the tracked paths of a revision."""
    output = git("ls-tree", "-r", "--name-only", revision)
    return {line for line in output.splitlines() if line}


def changed_paths(base: str, head: str) -> set[str]:
    """Return the paths a revision range adds, removes or modifies."""
    output = git("diff", "--name-only", f"{base}..{head}")
    return {line for line in output.splitlines() if line}


def commits_in_range(base: str, head: str) -> list[str]:
    """Return the commit SHAs added by a revision range."""
    output = git("log", "--format=%H", f"{base}..{head}")
    return [line for line in output.splitlines() if line]


def merge_result_tree(base: str, candidate: str) -> tuple[str | None, str]:
    """Compute the tree of merging the candidate into the base.

    ``merge-tree`` evaluates the merge without moving a single ref, so the
    result can be inspected before anything is committed. Returns the tree
    object and an empty string on success, or ``None`` and a reason.
    """
    result = subprocess.run(
        ["git", "merge-tree", "--write-tree", "--name-only", base, candidate],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    if result.returncode != 0 or not lines:
        detail = " ".join(lines[1:]) if len(lines) > 1 else result.stderr.strip()
        return None, detail or "merge is not conflict-free"
    return lines[0].strip(), ""


def check_tree_conservation(base: str, candidate: str) -> tuple[bool, str]:
    """Merging the candidate into the base must not delete a base file."""
    tree, reason = merge_result_tree(base, candidate)
    if tree is None:
        return False, f"merge of {candidate} into {base} is not conflict-free: {reason}"
    base_files = tracked_files(base)
    result_files = tracked_files(tree)
    lost = sorted(base_files - result_files)
    if lost:
        listing = ", ".join(lost)
        return False, f"{len(lost)} file(s) from the base are lost by the merge: {listing}"
    return True, f"{len(base_files)} base file(s) survive the merge, {len(result_files)} in the result"


def check_exec_bits(candidate: str) -> tuple[bool, str]:
    """Every tracked shell script must carry the executable bit."""
    offenders: list[str] = []
    total = 0
    for line in git("ls-tree", "-r", candidate).splitlines():
        parts = line.split("\t", 1)
        if len(parts) != 2:
            continue
        mode, path = parts[0].split(" ", 1)[0], parts[1]
        if not path.endswith(".sh"):
            continue
        total += 1
        if mode != "100755":
            offenders.append(f"{path} (mode {mode})")
    if offenders:
        return False, f"{len(offenders)} of {total} script(s) not executable: " + ", ".join(offenders)
    return True, f"{total} shell script(s) executable"


def check_identity(base: str, candidate: str) -> tuple[bool, str]:
    """Commits added by the candidate must use a GitHub noreply identity."""
    offenders: list[str] = []
    added = commits_in_range(base, candidate)
    for sha in added:
        record = git("log", "-1", "--format=%ae%x00%ce", sha).split("\x00")
        fields = [field.strip() for field in record if field.strip()]
        for label, email in (("author", fields[0]), ("committer", fields[1])):
            if not NOREPLY_EMAIL_RX.search(email):
                offenders.append(f"commit {sha[:9]}: {label} identity is not a GitHub noreply address")
    if offenders:
        return False, "; ".join(offenders)
    return True, f"{len(added)} commit(s) use a noreply identity"


def check_trailers(base: str, candidate: str) -> tuple[bool, str]:
    """Commits added by the candidate must not carry a Co-Authored-By trailer."""
    offenders: list[str] = []
    for sha in commits_in_range(base, candidate):
        message = git("log", "-1", "--format=%B", sha)
        if CO_AUTHORED_BY_RX.search(message):
            offenders.append(f"commit {sha[:9]}: Co-Authored-By trailer")
    if offenders:
        return False, "; ".join(offenders)
    return True, "no Co-Authored-By trailer in the added commits"


def check_hygiene(base: str, candidate: str) -> tuple[bool, str]:
    """The repository's own hygiene checker must pass for the range.

    A checker without range support ignores ``--commits`` and still exits 0.
    That is a false green, so the output is inspected for evidence that the
    range was actually scanned.
    """
    checker = REPO_ROOT / "scripts" / "check_public_hygiene.py"
    if not checker.exists():
        return True, "hygiene checker not present - skipped"
    result = subprocess.run(
        [sys.executable, str(checker), "--commits", f"{base}..{candidate}"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    output = (result.stdout + result.stderr).strip()
    if result.returncode != 0:
        summary = "; ".join(line.strip() for line in output.splitlines()[1:] if line.strip())
        return False, summary or "hygiene check failed"
    added = len(commits_in_range(base, candidate))
    if added and "commit" not in output:
        return False, (
            "hygiene checker ignored --commits and reported a file-only pass; "
            "merge the range-capable checker before relying on this result"
        )
    return True, output.splitlines()[-1].strip() if output else "hygiene check passed"


def check_rewrite_delta(original: str, rewritten: str) -> tuple[bool, str]:
    """A rewritten history must change exactly the same paths as the original."""
    original_base, original_head = split_range(original)
    rewritten_base, rewritten_head = split_range(rewritten)
    original_paths = changed_paths(original_base, original_head)
    rewritten_paths = changed_paths(rewritten_base, rewritten_head)
    missing = sorted(original_paths - rewritten_paths)
    extra = sorted(rewritten_paths - original_paths)
    if missing or extra:
        parts = []
        if missing:
            parts.append(f"{len(missing)} path(s) no longer changed: " + ", ".join(missing))
        if extra:
            parts.append(f"{len(extra)} path(s) additionally changed: " + ", ".join(extra))
        return False, "; ".join(parts)
    return True, f"{len(original_paths)} changed path(s) identical in both ranges"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", required=True, help="branch the candidate is merged into")
    parser.add_argument("--candidate", required=True, help="ref proposed as merge result")
    parser.add_argument("--original-range", help="original history as <base>..<head>")
    parser.add_argument("--rewritten-range", help="rewritten history as <base>..<head>")
    args = parser.parse_args(argv)

    checks: list[tuple[str, callable]] = [
        ("tree-conservation", lambda: check_tree_conservation(args.base, args.candidate)),
        ("exec-bit", lambda: check_exec_bits(args.candidate)),
        ("identity", lambda: check_identity(args.base, args.candidate)),
        ("trailers", lambda: check_trailers(args.base, args.candidate)),
        ("hygiene", lambda: check_hygiene(args.base, args.candidate)),
    ]
    if args.original_range or args.rewritten_range:
        if not (args.original_range and args.rewritten_range):
            print("ERROR: --original-range and --rewritten-range must be used together", file=sys.stderr)
            return 2
        checks.append(
            ("rewrite-delta", lambda: check_rewrite_delta(args.original_range, args.rewritten_range))
        )

    failed = 0
    for name, check in checks:
        try:
            ok, detail = check()
        except (GitError, ValueError) as error:
            ok, detail = False, str(error)
        status = "PASS" if ok else "FAIL"
        print(f"{name:<18} {status}  {detail}")
        if not ok:
            failed += 1

    if failed:
        print(f"\n{failed} check(s) failed - do not merge yet.", file=sys.stderr)
        return 1
    print("\nAll checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
