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

Independently of the merge mechanics, the code review of branch
`qa-hardening` found one regression that should not be merged as-is (C1: the
new `orchestrate add` command persists secrets unredacted and hands them to
the LLM) and a set of loop-control defects (C2-C8). Those are listed in
"Code-level findings in branch `qa-hardening`" below; C1 is part of the
procedure, the rest are follow-ups.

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

This is worth calling out because the QA report shipped on branch
`mx6lq3ey` (`docs/branch-consolidation-qa.md`, section B-1) documents the
broken invocation as the verified remedy — `--range
main..fleet/selbst-orchestrierend-qa-hardening --apply` — and quotes the
tool's `Hygiene check PASSED` output as proof that it worked. That output is
reproduced exactly by the broken run, because the checker validates leaks and
not content. Following the report as written produces the merge conflict and
the nine deleted files described above.

The tool's own test suite does not cover this: `tests/test_rewrite_commit_identity.py`
is genuine work — it builds real git repositories and asserts on real git
plumbing, including that the tree and the commit message survive the rewrite —
but every case uses a range whose base is also the rewritten commit's
original parent. The divergent case, where the base has moved on since the
branch was cut, is not exercised.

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

## Code-level findings in branch `qa-hardening`

These are independent of the merge mechanics but decide whether the branch
should be merged in its current form. Every finding below was reproduced on
the branch content, not read off a diff.

### C1 — `orchestrate add` persists secrets unredacted and ships them to the LLM (high, regression)

`add_task` in `src/orchestrator_service.py:265-296` takes the task text,
passes it through `plan_utils.sanitize_task_text` (which only collapses
whitespace and replaces brackets, `src/orchestrator_plan.py:51-58`) and writes
the result **unredacted** into `@fix_plan.md` and `@fix_plan.md.bak`. The same
text goes into `events.jsonl` through `_emit_event` and to stdout.

Reproduced on the branch:

```
redact_secrets ->  Nutze Key [REDACTED] hier

# @fix_plan.md
- [ ] Nutze Key sk-<REDACTED-EXAMPLE-KEY> hier (NEU)

# events.jsonl
{"action": "orchestrate_add", "task": "Nutze Key sk-<REDACTED-EXAMPLE-KEY> hier", ...}

# stdout
Aufgabe hinzugefuegt: Nutze Key sk-<REDACTED-EXAMPLE-KEY> hier
```

`io_utils.redact_secrets` exists and catches the value, and every other
persistence path uses it — `write_knowledge` calls `redact_secrets`,
`log_decision` calls `io_utils.short`, which calls `redact_secrets`. The
`orchestrator_decisions.jsonl` entry from the same run reads
`Nutze Key [REDACTED] hier`, which shows the asymmetry directly.
`add_task` is the only path that skips it.

`@fix_plan.md` is then embedded verbatim into the LLM prompt:
`prompts.analyze_prompt` (`{fix_plan[:2000]}`), `prompts.replan_prompt`
(`{current_plan}`, untruncated), `prompts.stuck_prompt`,
`prompts.stall_intervention_prompt`, `prompts.escalation_prompt` and
`prompts.summary_prompt`. The secret therefore leaves the machine through the
provider CLI.

This is a **regression introduced by the branch**: `main` has no `add`
command at all — commit `bff8d30` added only the *documentation* of
`orchestrate add`, and the CLI dispatch in `origin/main:src/gemini_orchestrator.py`
has no `add` branch. The branch also contradicts its own commit message,
which claims "redact credentials before logging or persisting".

Fix: apply `io_utils.redact_secrets` to the task text in `add_task` before it
is written, emitted and printed.

### C2 — The shared knowledge store loses writes under concurrency (high, pre-existing)

`write_knowledge` in `src/memory_interface.py:46-58` is an unguarded
read-modify-write on `knowledge.json`: load the whole file, mutate, write the
whole file back. `atomic_write_text` makes each individual write atomic, but
not the read-modify-write sequence.

Reproduced with 10 concurrent writer processes:

```
concurrent writers : 10
keys persisted    : 5
lost writes       : 5
```

This is the exact multi-agent scenario the project exists for. The same
pattern exists on `main` (`origin/main:src/memory_interface.py:46-54`), so
this is a pre-existing limitation rather than a regression, and it also
affects `summaries.json` and `provider_status.json`.

### C3 — Completion detection matches the ordinary phrase "no errors" (medium)

`ralph-system/lib/response_analyzer.sh:73` treats a log line as completion
when it matches

```
\b(all tests? pass(ed|ing)?|build (succeeded|successful)|no errors?|tests? green)\b
```

`no errors?` matches "Checked the code, no errors so far.".
`ralph-system/ralph_loop.sh:298-302` requires two consecutive hits, after
which the loop reports `project_complete` and exits although tasks are still
open.

### C4 — The circuit breaker trips on any occurrence of the word "error" (medium)

`ralph-system/ralph_loop.sh:418` classifies a loop as failed with

```bash
if grep -q "error\|Error\|ERROR" "$output_file"; then
```

which matches "no errors found", "error handling implemented" and
"src/error.ts". `ralph-system/lib/circuit_breaker.sh:70-85` counts
consecutive matches, so three such loops open the breaker and
`ralph-system/ralph_loop.sh:556-562` halts the loop. The breaker reacts to
the *word*, not to a failure.

### C5 — The stagnation detector is inert in a dirty project (medium)

`count_changed_files` in `ralph-system/ralph_loop.sh:451-454` counts
`git status --porcelain`, which includes every pre-existing change in the
project. In a project with one untracked file it returns 1 while
`git diff --name-only` returns 0. `ralph-system/lib/circuit_breaker.sh:77-81`
only increments `no_progress` when `files_changed == 0`, so in any dirty
project the stagnation breaker never trips.

### C6 — The numeric sanitisation in `record_loop_result` is a no-op (low)

`ralph-system/lib/circuit_breaker.sh:55-57`:

```bash
for value in "$files_changed" "$output_length"; do
    [[ "$value" =~ ^[0-9]+$ ]] || value=0
done
```

The loop variable `value` is discarded; `files_changed` and `output_length`
keep their raw values and are then used in bash arithmetic
(`[[ "$files_changed" -eq 0 ]]`, line 77), where a non-numeric string is
evaluated as an arithmetic expression.

### C7 — The Windows path guard in the security test cannot match (low)

`tests/test_security_regressions.py:63` uses

```python
re.finditer(r"(C:\\\\Users\\\\|/home/[a-z0-9_-]+/|/Users/[A-Za-z0-9_-]+/)", content)
```

In a raw string `\\\\` means two literal backslashes, so the pattern matches a
drive path that itself contains doubled separators, but not the single
separator that a real Windows path uses. The guard silently passes for the
most likely leak on the platform this project is used on. The production rule
in `scripts/check_public_hygiene.py:125` gets this right.

### C8 — Unescaped path in the generated `ralph` wrappers (low)

`ralph-system/install.sh:59-64` writes the wrapper target into
`printf '#!/bin/bash\nexec "%s" "$@"\n' "$target"` without escaping. A
`RALPH_HOME` containing a double quote produces a wrapper that does not work.

Code execution is **not** reachable: the generated line always starts with
`exec`, and a failed `exec` terminates a non-interactive shell while a
successful one replaces the process, so the injected text after the first
command is never reached. The realistic impact is a broken wrapper, and the
value comes from the installer's own arguments. Escaping the path is still
the right fix.

### Reported by the independent audit, not re-verified here

These were reported by a second, independent review of the branch and are
consistent with the source, but were not reproduced in this pass:

- the watch daemon escalates on every poll after the third stall
  (`src/orchestrator_watch.py:70-71`, `306-309`), because `interventions` is
  never reset and `last_change_time` is pushed forward on every stall;
- `summaries.json` is written by two components with whole-file overwrite, and
  the 64 KB cap silently drops summaries;
- `events.jsonl` grows without bound and is fully rescanned on every append;
- `read_ralph_status()` was dropped from the public API and the file it reads
  (`.ralph_status.json`) is never written by any component;
- `write_hint` truncates by characters while the cap is enforced in bytes, so
  a hint of non-ASCII characters silently fails to be written;
- `tests/conftest.py` sets the watch-tuning environment variables after
  `orchestrator_config` was imported, so they have no effect;
- `tests/test_orchestrator_service.py:74` asserts `in (0, 1)`, which is always true;
- no test distinguishes an atomic temp-file rename from a plain truncate-write,
  and `sanitize_task_text` is not covered on the `add_task` path — replacing
  either with a broken variant leaves the suite green.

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

# 3b. Clear C1: redact the task text before add_task persists it.
#     In src/orchestrator_service.py, apply io_utils.redact_secrets to the
#     task text before it is written to @fix_plan.md, emitted into
#     events.jsonl and printed.
git commit -m "fix(orchestrator): redact secrets in orchestrate add"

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
