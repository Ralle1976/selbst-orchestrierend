# Visual Proof & Käufer-Veto

Audit of 2026-12-04 on branch `fleet/job-mx8j4t4k-f6ed03`.

This document records what was actually **run and seen**, which gate verdicts
two independent reviewers gave, what was fixed afterwards, and what is still
open. Where a claim could not be verified on this host, that is written down
instead of being glossed over.

## 1. What was proven, and how

The product is a command line tool, so "visual proof" means the **rendered
terminal output**, not a web UI. Everything below was produced by the real
product code on a real machine:

- **Real terminal, real OS screenshots.** Windows 11, Windows Terminal,
  Cascadia Mono. The screenshots are OS-level captures of the terminal window,
  not mockups.
- **A scripted user journey** in a throwaway `HOME`, so the real
  `~/.claude-memory` and `~/.claude/commands` were never touched.
- **The offline proof runner** `scripts/run_proof.sh`, which exercises the
  documented journey end to end and prints one PASS/FAIL line per criterion.
  It runs in a throwaway home, needs no network and no LLM.

What could **not** be proven on this host, and why:

| Not proven | Reason |
|---|---|
| The quality of a plan written by a real model | No provider account, no credits, no network. The happy path used a local deterministic stand-in that implements the provider contract exactly. The orchestrator's own code (prompt building, marker extraction, validation, plan writing, task counting) is real and was exercised; the model's contribution is not. |
| The Ralph → Claude Code loop | No Claude Code CLI on this host. `ralph --help`, `install.sh` and the circuit breaker were exercised. |
| The tmux monitor dashboard | No tmux on this host. |
| The watch daemon against a live Ralph | Requires a running Ralph loop. |
| The provider fallback chain firing | Requires two providers configured. The chain is present in the code and the priority order was read, not observed. |

## 2. The two gates and their verdicts

Two reviewers looked **only** at the claims sheet and the rendered
screenshots - no source code, no repository, no internet. They are the
"null-context" check that the rendered result alone does not sell a product it
cannot deliver.

### Gate 1 - Anti-Slop (rendered quality): `REJECT: AI-SLOP-VETO`

The reviewer rejected the rendered output. The reasons were, in its own words:

- the first-run screen is "a raw internal error message with a leaked sandbox
  path and not a single line of solution" - the tool never mentions the
  answer its own README gives (`gemini auth login`);
- the same failure is printed twice, in two languages;
- the screens do not look like one product: `orchestrate` speaks German prose,
  `ralph --help` and the consolidator status speak English with a designed
  layout;
- `ralph --help` prints an absolute local path as its usage line;
- the console output has no visual hierarchy at all - information, error and
  success have the same weight;
- the generated plan mixes two incompatible priority vocabularies
  (`Prioritaet: HOCH` and `(NEU)`).

### Gate 2 - Buyer veto: `NO-VETO`

The buyer verdict was **"try"**, trust calibration **30 %**, buyer type **3/5**
("the pragmatic solo AI-tooling tinkerer"). In its own words: "Promising,
unpolished, and - crucially - not lying to me." The buyer would not put it on
a live project yet, because the first-run experience is a cryptic exit 1 with
no recovery hint and the flagship model is not the one on the invoice.

The buyer also named the single most valuable change, and it matches what the
audit found: "a tool that knows how to print a beautiful provider table should
print it at the moment of failure."

### Reading of the two verdicts

The gates disagree, and that is the honest result: the product is not a toy,
but the first five minutes are not sellable. Both reviewers landed on the same
root cause - **the tool does not tell the user what to do when it fails**.

## 3. The root cause behind most findings

The orchestrator never calls a `gemini`, `qwen` or `kimi` binary. It starts
`node <ORCHESTRATOR_CLI_DIR>/<provider>-cli` with a JSON request on stdin and
reads a one-line JSON answer back.

**That wrapper was never shipped and never documented.** `git log --all
--diff-filter=A --name-only` shows the file name `gemini-cli` never appeared
in the repository at all, and none of the ten documented installation steps
created it. A buyer who followed the README to the letter got a system whose
headline feature could not run, and the failure message pointed at an internal
path instead of at the missing step.

The contract is now documented in [provider-cli.md](provider-cli.md).

## 4. Fixed in this branch

| Finding | Fix |
|---|---|
| Provider wrapper never shipped or documented | `provider-clis/provider-cli.js` ships with the repository and is installed by `provider-clis/install.py` under the three provider names. The contract is documented in `docs/provider-cli.md`. |
| First failure produced a raw internal message | `orchestrate_cli_client.py` now names the missing file, the directory, the install command and the diagnostic. |
| The same failure was printed twice, in two languages | The service layer now states the **consequence** (`ABBRUCH: Initialisierung ohne PROMPT.md / @fix_plan.md.`) instead of repeating the cause. |
| No preflight diagnostic | New command `orchestrate doctor`: checks Node.js, the provider wrapper, the memory directory and the optional extras, and prints the remedy for everything missing. |
| No visual hierarchy in the console | New `src/orchestrator_ui.py` gives the doctor aligned columns, status markers and colour (red / green / yellow / cyan), and marks errors in red. Colour is suppressed when the output is not a terminal or `NO_COLOR` is set. |
| `ralph --help` printed an absolute local path as its usage line | The help now uses the installed entry point `ralph`. |
| `orchestrate add` claimed a watch daemon would pick the change up, even when none was running | The hint is now only printed when a daemon is actually alive; otherwise it says how to start one. |
| The watch daemon read `.ralph_status.json`, a file no component ever writes (Ralph writes `status.json`) | The watch daemon reads `status.json` now and keeps `.ralph_status.json` as a fallback. The documentation named the wrong file in three places and was corrected. |
| `scripts/claude_start.sh` ignored `ORCHESTRATOR_MEMORY_DIR` and always used `~/.claude-memory`, so the daemon and the CLI ran on two different states | The entry point uses the same directory as the orchestrator. |
| `claude_start.sh` hardcoded `python3`, which does not exist on many Windows installations | The interpreter is detected (`python3`, then `python`), and `--help` works even without Python. |
| `MEMORY_DIR` was documented but never read by any code | The documentation now names the variable the code actually reads. |
| `jq` was listed as a hard prerequisite although every use degrades gracefully | Documented as optional. |
| The provider table named "Gemini Pro" while the code calls `gemini-2.0-flash` | Table now carries the model actually used, plus the free tier (`GEMINI_TIER=free`: `gemini-3.0-flash`, ~60 calls/day, 1M context). |
| "Gemini consolidates every 5 min" did not hold on the documented path | The claim now states that it applies while the consolidator daemon runs. |
| The documented provider customisation recipe produced a `KeyError` | The recipe now lists all keys an entry needs. |
| `docs/architecture.md` documented a `SharedMemory` class, a `MEMORY_PATH` variable and an `agent_states.json` file - none of which exist | Corrected to the module functions and files that do exist. |
| The consolidation cadence was documented as 30 minutes in two places and 5 minutes in the README | Unified on the value the code uses. |

## 5. Still open

These were found, are real, and were **not** fixed in this branch.

| # | Severity | Finding |
|---|---|---|
| 1 | high | **The orchestrator never falls back.** `init`, `analyze`, `replan`, `stuck` and `summary` always use the Gemini wrapper. The automatic fallback to Qwen and Kimi exists only in the memory consolidator. The README said "automatic fallback" without that distinction; it now says it, but the behaviour is unchanged. |
| 2 | high | **The 2M context claim is not exercised.** The provider's context window is 2M tokens, but the orchestrator sends the last 50 events and 10 knowledge entries - a typical prompt is a few thousand tokens. "Sees EVERYTHING" was in the architecture diagram; it is now stated as the provider's window, not as what the code sends. |
| 3 | high | **Ralph never logs events.** `events.jsonl` is written by `memory event` and by `orchestrate add` only. The loop itself never writes to it, so "Claude logs events → back to Gemini" is not closed by the system. |
| 4 | high | **The watch daemon's hints are never read by Ralph.** `.orchestrator_hints.md` is written by the daemon and read by `orchestrate hint`, but no file under `ralph-system/` opens it. The stall-handling value chain ends at an orphan file. |
| 5 | high | **macOS is broken in the execution loop.** `ralph_loop.sh` calls `timeout` and `date -Iseconds`, which come from GNU coreutils and are not present on macOS. The script prints macOS install hints, so macOS is meant to be supported. `coreutils` is not in the prerequisites. |
| 6 | medium | **Two languages, two design languages.** `orchestrate` prints German prose, `ralph --help` and the consolidator status print English with a designed layout. A consistent language across the CLI was not attempted - it would touch every user-visible string. |
| 7 | medium | **The plan mixes priority vocabularies.** Generated plans use `(Prioritaet: HOCH)`, a task added during the session is marked `(NEU)`. An executor cannot rank the second one against the first. |
| 8 | medium | **The orchestrator's own LLM calls are not budgeted.** The daily limit is only enforced on the consolidator path. `init`, `analyze`, `stuck` and every watch intervention go through `call_llm` and are never counted, so the "0.5 % of the budget" headroom claim is not enforced where the calls happen. |
| 9 | medium | **The Windows batch wrapper is refused.** On Windows the provider CLIs are installed as `.cmd` files, which cannot be started without a shell, and the prompt would then be parsed as shell syntax. The wrapper refuses with an explanation instead. Windows users need Git Bash or WSL for the LLM half. This is a deliberate safety trade-off, not an oversight. |
| 10 | low | The `MEMORY_CONTEXT` snippet in `docs/architecture.md` reads the context but never passes it to a prompt. |

## 6. Reproducing this

```bash
# The offline journey, one PASS/FAIL line per criterion (no network, no LLM)
python3 provider-clis/install.py --help
bash scripts/run_proof.sh

# The diagnostic
orchestrate doctor
```

`scripts/run_proof.sh` covers 31 criteria: the memory interface, the project
wizard, the orchestrator commands, the consolidator, the provider wrapper
installation, the Ralph installation and the repository gates.

## 7. Environment of the measurement

- Windows 11, Windows Terminal (Cascadia Mono), 1920x1032
- Python 3.14.2, Node.js v24.12.0, Git Bash 5.3.9
- No tmux, no jq, no Claude Code CLI, no provider CLI on the host
- Test suite: 350 passed, 6 skipped - four skips are symlink guards that need
  privileges this Windows host does not grant, two are the provider wrapper
  round trip, which needs a directly executable provider binary (a POSIX
  situation; on Windows the provider is a batch file and is refused, see
  finding 9)
- Linter clean, public hygiene check clean on the working tree

The screenshots are kept outside the repository on purpose: they contain
absolute local paths, and a raster image would slip past the hygiene check,
which skips binary files.
