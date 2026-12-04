# Branch consolidation proposal for `main`

Verified merge proposal for the current consolidation round. The earlier
round is documented in `branch-consolidation-plan.md`; this document covers
the state after that round was consolidated.

- Review base: `origin/main` @ `3065415`
- Candidate: `fleet/job-mx8in3ah-9886d3`
- Tooling: git 2.54.0, Python 3.14.2, pytest 9.2.0, ruff 0.17.6
- Date: 2026-12-04

## Verdict

The candidate is a **pure fast-forward** on `main`: `main` is an ancestor of
the candidate and 0 commits behind, so the merge needs no merge commit. The
candidate carries the 21 commits of the consolidation round plus this round's
own commits. There are **no merge conflicts**, no auto-generated files in the
diff, and **no content is lost** from any open branch.

One blocker had to be cleared before the candidate became mergeable: the
repository's own pre-merge gate failed the exec-bit check. That fix is part
of the candidate (see "Blocker cleared"). With it, every gate passes.

No merge was performed. `main` is untouched.

## Branch inventory

Every open branch is either fully contained in the candidate or superseded by
a patch-identical rewrite of its commits.

| Branch | HEAD | Commits not patch-applied in candidate | Status |
| --- | --- | --- | --- |
| `fleet/job-mx7q68c0-b1faff` | `fe73edb` | 0 | candidate base |
| `fleet/job-mx7kehzg-8f8753` | `3065415` | 0 | identical to `main` |
| `fleet/job-mx68z3jm-88b7ae` | `6ecd65e` | 0 | contained |
| `fleet/job-mx6uwh4y-2500b1` | `12d2c21` | 0 | contained |
| `fleet/job-mx6lq3ey-6ea951` | `5ddebe0` | 0 | superseded by `caefe1c` |
| `fleet/job-mx76mbfz-93ecb9` | `64f5623` | 0 | superseded by `abe2cc5` |
| `fleet/job-mx7pdto7-b709ec` | `1ce7e5e` | 0 | superseded by `7f6424e` |
| `fleet/selbst-orchestrierend-qa-hardening` | `0b2fc5d` | 0 | superseded by `7f6424e` |

### Supersession proof

`git cherry <candidate> <branch>` reports every commit of every open branch
with a leading `-`, i.e. the patch is already applied. The three superseded
commits were additionally compared by patch id:

| Superseded commit | Rewrite in candidate | Patch id |
| --- | --- | --- |
| `5ddebe0` | `caefe1c` | `ec5522533c58324d5a03af807cd9f7746a391ec9` |
| `64f5623` | `abe2cc5` | `e088e63af492ab431824f88f196223ccd2531eeb` |
| `0b2fc5d` | `7f6424e` | `ca3524ce4681cd536c2a0fc1ca723ed201babddc` |

The rewrites differ from the originals only in commit identity. A file-level
cross-check confirms that **no file present at any branch tip is missing in
the candidate**.

## Verification results

Measured on the candidate in an isolated linked worktree. The shared project
folder was left untouched.

| Check | Result |
| --- | --- |
| `pytest` | **336 passed, 4 skipped** |
| `ruff check .` | **clean** |
| hygiene, working tree | **PASS**, 0 findings across 72 files |
| hygiene, history (candidate refs only) | **PASS**, 0 findings across every commit and blob reachable from the candidate |
| `scripts/verify_consolidation.py` | **PASS**, all six checks |
| `scripts/run_proof.sh` | **PASS**, 24 of 24 criteria |
| conflict markers in tree | 0 |
| binaries / build artefacts in diff | none |
| `git diff --check` | 1 cosmetic finding, see below |

The four skipped tests are platform guards (`symlinks not permitted on this
platform`) in `test_orchestrator_io.py`, `test_orchestrator_service.py`,
`test_orchestrator_watch.py` and `test_project_wizard.py`. They are not
failures; the measuring host cannot create symlinks, so these four cases are
**not verified here** and will run for the first time on CI.

`main` carries no test suite, so the suite result is a property of the
candidate only.

## Blocker cleared: exec bits

`scripts/verify_consolidation.py` initially failed the exec-bit check: three
of nine tracked shell scripts carried mode `100644`.

- `ralph-system/lib/circuit_breaker.sh`
- `ralph-system/lib/response_analyzer.sh`
- `scripts/run_proof.sh`

`scripts/run_proof.sh` is documented as a direct invocation, so on a POSIX
host the documented usage fails with a permission error. The candidate fixes
all three with a **mode-only change**; no file content changed.

## Zero-leak findings

The history scan (`--history`) covers every commit and blob reachable from
**any ref**. In the full clone it reports five findings, all of which live on
branches that are superseded and **not** part of the candidate:

- `1ce7e5e` — author and committer identity are not a GitHub noreply address
- `0b2fc5d` — author and committer identity are not a GitHub noreply address
- `5ddebe0` — commit trailer artefact

None of these commits is reachable from the candidate or from `main`. An
isolated clone of the candidate alone passes the history scan with 0 findings
across 31 commits and 117 blobs.

Consequence: **merging the superseded branches would re-introduce the leak
that their rewrites removed.** They must be deleted, not merged.

## Uncommitted work in the shared checkout

The shared project checkout was **not** clean when this round started: seven
tracked files were modified and three files were untracked. Per the
consolidation rule for a dirty worktree, no merge was executed there and
nothing in it was touched; all verification ran in an isolated linked
worktree.

Compared against the candidate:

| File | State in shared checkout | Compared with candidate |
| --- | --- | --- |
| `src/multi_provider_consolidator.py` | modified | identical |
| `src/orchestrator_config.py` | modified | identical |
| `tests/test_multi_provider_consolidator.py` | modified | identical |
| `.github/workflows/tests.yml` | untracked | identical |
| `scripts/run_proof.sh` | untracked | identical |
| `ralph-system/ralph_loop.sh` | modified | identical content, mode `100644` vs `100755` |
| `CONTRIBUTING.md` | modified | differs |
| `README.md` | modified | differs |
| `scripts/check_public_hygiene.py` | modified | differs |
| `tests/test_public_hygiene.py` | untracked | differs |

Two of the differing files are the narrower shape of the hygiene work: the
uncommitted `scripts/check_public_hygiene.py` has no history add-on, and the
uncommitted `tests/test_public_hygiene.py` does not cover it. The candidate
carries the fuller versions of both.

The uncommitted `README.md` deserves a deliberate decision: it drops the
`Claude Code CLI` prerequisite line and relaxes the `tmux` note, and it
points the table-of-contents entry at a second `Konfiguration` anchor.

This uncommitted work is on no branch and is therefore **not** part of this
proposal. It has to be reviewed and then either committed or discarded on
purpose — a reset or clean in the shared checkout would destroy it.

## Merge procedure

```bash
git checkout main
git fetch origin
git merge --ff-only fleet/job-mx8in3ah-9886d3
```

`--ff-only` is the safe form: it refuses to create a merge commit and fails
loudly if `main` has moved. If `main` has advanced in the meantime, re-run
this verification on the new base before merging.

Rollback is trivial because the merge is a fast-forward: `git reset --hard
3065415` on `main` restores the previous state.

After the merge, delete the superseded branches listed in the inventory so
the history scan stays clean.

## Follow-ups

1. `src/orchestrator_templates.py` ends with an extra blank line
   (`git diff --check`: "new blank line at EOF"). Cosmetic, no gate flags it;
   left unchanged to keep this candidate a verification-only branch.
2. The four symlink-guarded tests are unverified on this host.
3. CI runs Python 3.12; this measurement used Python 3.14.2. The suite is
   green on 3.14.2, but the CI interpreter is not the measured one.
4. `fleet/job-mx7kehzg-8f8753` is identical to `main` and can be deleted
   without a merge.
