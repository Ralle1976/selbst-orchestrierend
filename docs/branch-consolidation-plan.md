# Branch consolidation plan (Tier 2 QA)

Review of the three open feature branches against `main`, with a verified
merge proposal. This document is the Tier-2 consolidation report; the
per-branch QA report that ships with the identity-rewrite branch covers the
code level of that branch in more detail.

- Review base: `origin/main` @ `3065415` ("chore(ci): enable zero-leak public hygiene workflow")
- Tooling: git 2.54.0, Python 3.11.15, pytest 9.0.2, ruff 0.15.10
- Date: 2026-12-03

## Verdict

All three branches merge into `main` **without a single conflict**, and the
result is independent of the merge order. The merge is nevertheless **not
ready to be executed as-is**: the zero-leak gate that branch
`fleet/job-mx68z3jm-88b7ae` introduces would fail on two of the three
branches, and the identity-rewrite tool that branch
`fleet/job-mx6lq3ey-6ea951` ships for exactly this purpose loses file
content when used on the range it is meant for.

Two blockers (B1, B2) and one high-severity defect in the remediation tool
itself (B3) have to be cleared first. The procedure below clears all three
and was executed end to end; the merged result passes every check.

## Branches under review

| Branch | HEAD | Commits ahead of `main` | Content |
| --- | --- | --- | --- |
| `fleet/job-mx68z3jm-88b7ae` | `00de2e5` | 4 | history/commit-metadata leak scanner, CI gate, docs, shell exec bits |
| `fleet/job-mx6lq3ey-6ea951` | `5ddebe0` | 1 | branch QA report, identity-rewrite tool, tests for it |
| `fleet/selbst-orchestrierend-qa-hardening` | `0b2fc5d` | 1 | `src/` split into focused modules, hardening, 278-test suite |

## Verification results

Measured per branch in an isolated `git worktree`, and again on the merged
result.

| Check | `main` | `mx68z3jm` | `mx6lq3ey` | `qa-hardening` | all three merged |
| --- | --- | --- | --- | --- | --- |
| `pytest tests/` | no tests present | 17 passed | 16 passed | 278 passed, 4 skipped | **311 passed, 4 skipped** |
| `ruff check .` | 11 errors | 11 errors (pre-existing) | 11 errors (pre-existing) | **clean** | **clean** |
| hygiene, working tree | PASS (32 files) | PASS | PASS | PASS | **PASS (64 files)** |
| hygiene, CI range `3065415..HEAD` | n/a | **PASS** | **FAIL (1)** | **FAIL (2)** | **FAIL (3)** |
| merge conflicts into `main` | n/a | 0 | 0 | 0 | **0** |

The four skipped tests are platform guards (`symlinks not permitted on this
platform`) in `test_orchestrator_io.py`, `test_orchestrator_service.py`,
`test_orchestrator_watch.py` and `test_project_wizard.py`; they are not
failures.

The 11 ruff errors are pre-existing on `main` (`F841`/`F541`/`F401`/`E722` in
`src/gemini_orchestrator.py`, `src/memory_interface.py`,
`src/multi_provider_consolidator.py`, `src/project_wizard.py`). Branch
`qa-hardening` is the only branch that removes them, and the merged result is
lint-clean.

### Merge compatibility

- Every branch merges into `main` on its own and in every pairwise
  combination, with zero conflicts (`git merge-tree --write-tree`).
- The three branches merged in the order A → B → C and in the order C → B → A
  produce **byte-identical trees** (`a644f458f5f9b73e95fa7a17c4e0015d71ba500f`),
  so the merge is order-independent and no resolution strategy is needed.
- File overlap is limited to `README.md`, `ralph-system/{ralph_import,ralph_loop,setup}.sh`
  and `scripts/claude_start.sh` (A ∩ C). All of them auto-merge.

## Blockers

### B1 — Private work email in the commit history (critical)

`0b2fc5d` (branch `qa-hardening`) carries a private, non-noreply work email as
**both author and committer**. It is the only commit in the entire reachable
history with a non-noreply identity, and it is already published on
`origin/fleet/selbst-orchestrierend-qa-hardening`.

The rule that catches it is the repository's own
`noreply` rule in `scripts/hygiene_history.py`, which the CI gate from branch
`mx68z3jm` runs on every push to `main`. Consequences:

- A push of that branch to `main` fails the "Public Hygiene Gate" workflow.
- The leak cannot be removed by amending: the commit is already on the remote
  and the address is stored in the commit object itself.

Inspect it with:

```bash
git log -1 --format='%an <%ae> | %cn <%ce>' 0b2fc5d
```

### B2 — `Co-Authored-By` trailer trips the repository's own rule (high)

`5ddebe0` (branch `mx6lq3ey`) ends with a `Co-Authored-By:` trailer. The
working-tree rule `CO_AUTHOR_RX` in `scripts/check_public_hygiene.py` flags
every such trailer as a *commit trailer artifact*, so the CI range check
fails on this branch too — the branch that ships the tooling to fix identity
leaks fails the gate it is meant to support. The `Signed-off-by:` trailer on
the same commit is accepted and must be kept.

### B3 — The identity-rewrite tool loses files when used on its own branch (high)

`scripts/rewrite_commit_identity.py` (branch `mx6lq3ey`) rebuilds the commits
of a range and **re-parents the result onto the range's base tip** while
keeping the original trees. That is only correct when the base tip is the
original parent of the rewritten commit.

Branch `qa-hardening` was branched off `bff8d30`, which is **two commits
behind** the current `main` tip: `56782a8` ("chore(oss): add maintainer
governance and zero-leak hygiene script") and `3065415` ("chore(ci): enable
zero-leak public hygiene workflow") landed on `main` afterwards.

Rewriting with `--range main..qa-hardening` therefore produces a commit whose
parent is `3065415` but whose tree is the old tree. Against `main` that tree
looks like a deletion of nine files, and merging it yields `modify/delete`
conflicts:

```
CONFLICT (modify/delete): scripts/check_public_hygiene.py deleted in <branch> and modified in HEAD
```

Resolving those conflicts by taking the incoming side silently deletes:

```
.github/CODEOWNERS
.github/ISSUE_TEMPLATE/bug_report.md
.github/ISSUE_TEMPLATE/feature_request.md
.github/pull_request_template.md
.github/workflows/hygiene.yml
CONTRIBUTING.md
ROADMAP.md
SECURITY.md
scripts/check_public_hygiene.py
```

The tool's own validation does not catch this: it only runs the leak
hygiene check, never a content-preservation check. **Use the range that
starts at the original parent** (`bff8d30..<branch>`), which keeps the
parent and the tree intact; see the procedure below.

## Non-blocking findings

### N1 — `ralph-system/install.sh` is not executable (medium)

`README.md` documents `cd ralph-system && ./install.sh` (English and German
sections), and the script carries a `#!/bin/bash` shebang, but the file is
committed as mode `100644`. The documented invocation fails with *Permission
denied* on Linux and macOS.

Branch `mx68z3jm` already fixes exactly this class of problem for the five
pre-existing scripts (`chore: mark shell scripts executable`), but that commit
predates the existence of `install.sh`, so the merged result keeps the broken
mode. The sibling `ralph-system/lib/*.sh` files are `source`d, not executed,
so they need no execute bit.

The test suite cannot catch this: `tests/test_shell_scripts.py` invokes the
installer through `run_bash()`, which calls `bash <script>` explicitly and
therefore never exercises the execute bit.

### N2 — The CI commit of branch `mx68z3jm` cannot be pushed with the current credential (medium)

`00de2e5` changes `.github/workflows/hygiene.yml`. The GitHub credential on
this machine is an OAuth app login with the scopes `gist`, `read:org`, `repo`
— without `workflow`. GitHub rejects pushes whose commits add or change a
file under `.github/workflows/` for such a token. The local branch is
consequently one commit ahead of its remote.

Resolution: either merge the branch through a pull request (the workflow
change is applied by the merge, not by the push), or refresh the token with
`gh auth refresh -h github.com -s workflow`. This needs a maintainer
decision and is therefore not part of the procedure below.

### N3 — Branch `qa-hardening` is not based on the current `main` (medium)

`0b2fc5d`'s parent is `bff8d30`; the merge base with `origin/main` is
therefore `bff8d30`, not `3065415`. No fast-forward is possible for any of
the three branches, and the merge of `qa-hardening` has to reconcile the two
commits that landed on `main` in the meantime. The merge itself is conflict
free, but the divergence is the root cause of B3.

### N4 — `core.autocrlf=true` breaks shell scripts on Windows checkouts (low)

The repository sets `core.autocrlf=true` locally and has no `.gitattributes`
on `main`, so every Windows checkout receives CRLF line endings. The blobs in
git are LF, but the working copy is not, which produces
`bad interpreter: /bin/bash^M` when a shell script is run from a Windows
checkout under a POSIX shell. Branch `qa-hardening` adds a `.gitattributes`
with `*.sh text eol=lf`, which fixes this — and it only takes effect for
files checked out after the attribute exists.

### N5 — The local `main` branch is stale (low)

The local `main` is at `bff8d30` and is two commits behind `origin/main`.
Any merge that targets the local `main` would merge against the wrong base.
Use `origin/main` or update the local branch first.

## Recommended merge procedure

The order matters in one place only: the identity rewrite has to happen
before the branch is merged, and the rewrite has to preserve the original
parent. Everything else is order-independent.

The merge itself has to be performed from a checkout whose **local** git
identity is the noreply address. The global identity on this machine is the
private work email, and merge and amend commits inherit the *committer* from
the local configuration — a merge run with the wrong local identity creates a
new leak in the merge commit and trips the gate again.

```bash
# 0. Prerequisites
git fetch origin
git checkout -B fleet/job-mx6uwh4y-2500b1 origin/main
git config user.name  "Ralle1976"
git config user.email "23187319+Ralle1976@users.noreply.github.com"

# 1. Clear B1: rewrite the identity of 0b2fc5d, keeping its original parent.
#    The range must start at the original parent bff8d30, not at main
#    (see B3).
git checkout -B work-c origin/fleet/selbst-orchestrierend-qa-hardening
git show origin/fleet/job-mx6lq3ey-6ea951:scripts/commit_identity.py        > scripts/commit_identity.py
git show origin/fleet/job-mx6lq3ey-6ea951:scripts/rewrite_commit_identity.py > scripts/rewrite_commit_identity.py
git show origin/fleet/job-mx68z3jm-88b7ae:scripts/check_public_hygiene.py    > scripts/check_public_hygiene.py
git show origin/fleet/job-mx68z3jm-88b7ae:scripts/hygiene_history.py         > scripts/hygiene_history.py
python scripts/rewrite_commit_identity.py \
  --range "bff8d30..work-c" \
  --identity "Ralle1976 <23187319+Ralle1976@users.noreply.github.com>" \
  --apply
# -> refs/rewritten/work-c ; dry run by default, --apply writes the ref,
#    the original branch is not moved and nothing is pushed.
git clean -fd

# 2. Clear B2: drop the Co-Authored-By trailer from 5ddebe0.
git checkout -B work-b origin/fleet/job-mx6lq3ey-6ea951
git commit --amend -m "$(git log -1 --format=%B | grep -v '^Co-Authored-By:')"

# 3. Clear N1: make install.sh executable.
git checkout -B work-c2 refs/rewritten/work-c
git update-index --chmod=+x ralph-system/install.sh
git commit -m "fix(ralph): mark install.sh executable"

# 4. Merge into main. Any order works; A first installs the gate.
git checkout main
git merge --no-ff origin/fleet/job-mx68z3jm-88b7ae   # N2: needs a token with workflow scope
git merge --no-ff work-b
git merge --no-ff work-c2

# 5. Publish the rewritten branches (force-with-lease, the old commits stay
#    reachable until this runs).
git push --force-with-lease origin refs/rewritten/work-c:fleet/selbst-orchestrierend-qa-hardening
git push --force-with-lease origin work-b:fleet/job-mx6lq3ey-6ea951
```

## Verified result of the procedure

The procedure above was executed in a throwaway clone and the merged result
was checked:

| Check | Result |
| --- | --- |
| merge conflicts | **0** |
| `pytest tests/` | **311 passed, 4 skipped** |
| `ruff check .` | **All checks passed** |
| `check_public_hygiene.py` (working tree) | **PASSED, 0 findings across 64 files** |
| `check_public_hygiene.py --commits "3065415..HEAD"` (what CI runs on push to `main`) | **PASSED, 0 findings across 10 commits** |
| `check_public_hygiene.py --history` | 3 findings, all from the *old* commits, still reachable through the remote-tracking refs until step 5 publishes the rewritten branches |

The rewrite itself was verified to be content preserving: tree `0416c1a4`
before and after, commit message byte-identical, author date unchanged, and
the original ref left untouched.

## What is deliberately not covered here

- No merge into `main` is performed by this document's author; the merge stays
  a maintainer decision.
- The two blockers are reported, not silently fixed on the affected branches:
  rewriting another branch's published history needs a force-push, which is
  outside the scope of this review.
- N2 needs a credential change (`gh auth refresh -s workflow`) and is a
  maintainer action by design.
