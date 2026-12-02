#!/usr/bin/env python3
"""Rewrite commit author/committer identities to one approved identity.

Use this when a commit carries an identity that must not be published, for
example a private work email instead of the GitHub noreply address. Only the
identity metadata changes; tree, message and dates are preserved.

The tool never moves an existing ref and never pushes. It builds a rewritten
branch under ``refs/rewritten/<name>`` and prints the exact push command a
human has to run after reviewing the result.

Dry run by default; ``--apply`` is required to create the rewritten commits.
The result is validated with the repository's own hygiene checker and the push
command is only printed when that check passes.
"""

from __future__ import annotations

import argparse
import pathlib
import sys

import commit_identity as identity

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent


def default_target_ref(head: str) -> str:
    """A local ref name derived from the head branch, without a remote prefix."""
    branch = head.rsplit("/", 1)[-1] if "/" in head else head
    return f"refs/rewritten/{branch}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Rewrite commit identities to an approved one (dry run by default)."
    )
    parser.add_argument(
        "--range",
        required=True,
        help="revision range to rewrite, for example main..fleet/feature",
    )
    parser.add_argument(
        "--identity",
        default="",
        help="approved identity as 'Name <email>' (default: the repo's noreply identity)",
    )
    parser.add_argument(
        "--target-ref",
        default="",
        help="local ref to write, defaults to refs/rewritten/<head branch>",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="actually create the rewritten commits (default: print the plan only)",
    )
    args = parser.parse_args(argv)

    root = REPO_ROOT
    try:
        base, head = identity.split_range(args.range)
        name, email = identity.resolve_identity(root, args.identity)
        commits = identity.list_commits(root, base, head)
    except identity.GitError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2

    if not commits:
        print(f"Nothing to rewrite in {args.range}.")
        return 0

    if not identity.NOREPLY_RX.search(email):
        print(
            f"WARNING: {email} is not a GitHub noreply address. "
            "The hygiene checker will reject it.",
            file=sys.stderr,
        )

    offenders = [c for c in commits if identity.needs_rewrite(c, name, email)]
    print(f"Range {args.range}: {len(commits)} commit(s), {len(offenders)} need rewriting.")
    for commit in offenders:
        subject = commit["message"].splitlines()[0] if commit["message"] else ""
        print(
            f"  {commit['sha'][:9]}  {commit['author_email']} / {commit['committer_email']}"
            f"  {subject[:60]}"
        )

    if not offenders:
        print("All commits already use the approved identity. No action needed.")
        return 0

    if not args.apply:
        print("\nDry run. Re-run with --apply to create the rewritten commits.")
        return 0

    target_ref = args.target_ref or default_target_ref(head)
    try:
        tip, _ = identity.rewrite_range(root, base, head, name, email)
        identity.run_git(root, "update-ref", target_ref, tip)
    except identity.GitError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2

    print(f"\nRewritten history written to {target_ref} ({tip[:9]}).")

    revision = f"{base}..{target_ref}" if base else target_ref
    ok, output = identity.run_hygiene_check(root, revision)
    print("\nHygiene check:")
    print(output)
    if not ok:
        print(
            "\nThe hygiene check FAILED. Do not push. Fix the reported findings first.",
            file=sys.stderr,
        )
        return 1

    print("\nHygiene check PASSED. Publish the rewritten branch with:")
    print(f"  git push origin {target_ref}:{head}")
    print("  (use --force-with-lease if the remote branch already exists)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
