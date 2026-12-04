# Visual Proof & Käufer-Veto

Audit of 2026-12-04 on branch `fleet/job-mx8nc89v-ebdddc`.

This document records what was **run and seen**, what two independent
reviewers said about it, what was changed because of them, and what is
still open. Where a claim could not be verified on this host, that is
written down instead of being glossed over.

## 1. What was proven, and how

The product is a command line tool, so "visual proof" means the **rendered
terminal output**, not a web UI.

- **Real terminal, real OS screenshots.** Windows 11, Windows Terminal,
  Cascadia Mono, 1920x1032 client area. The seven images are operating
  system level captures of a real terminal window, not mockups.
- **A scripted user journey** in a throwaway `HOME`, so the real
  `~/.claude-memory` and `~/.claude/commands` were never touched.
- **The offline proof runner** `scripts/run_proof.sh`, which exercises the
  documented journey end to end and prints one PASS/FAIL line per
  criterion. It runs in a throwaway home, needs no network and no LLM.
  Result: **31 criteria, 31 passed, 0 failed**.

### The seven scenes

| # | File | Shows |
|---|------|-------|
| 1 | `01-doctor.png` | `orchestrate doctor` on a fresh installation |
| 2 | `02-session.png` | `orchestrate next`, `orchestrate add`, the resulting plan file |
| 3 | `03-error.png` | `orchestrate analyze` without a provider - the failure path |
| 4 | `04-providers.png` | `consolidator status` - the provider table |
| 5 | `05-ralph.png` | `ralph --help` |
| 6 | `06-circuit.png` | `ralph --circuit-status` - the stagnation breaker |
| 7 | `07-template.png` | `orchestrate template` - the plan format |

### What is reconstructed, and what is real

The recording ran headless, without a keyboard, so nobody could type into
the terminal. A driver script replayed the commands and printed the shell
prompt itself.

**The prompt line and the echoed command are therefore reconstructed.
Everything below the command line is the unmodified output of the real
program.** The claims sheet handed to the reviewers states this explicitly,
so no reviewer was misled about what the images prove.

The screenshots live outside the repository on purpose: a raster image
would slip past the hygiene check, which skips binary files.

### What could **not** be proven on this host

| Not proven | Reason |
|---|---|
| The quality of a plan written by a real model | No provider account, no credits, no network. The happy path used a local deterministic stand-in that implements the provider contract exactly. The orchestrator's own code (prompt building, marker extraction, validation, plan writing, task counting) is real and was exercised; the model's contribution is not. |
| The Ralph -> Claude Code loop | No Claude Code CLI on this host. `ralph --help`, the installer and the circuit breaker were exercised. |
| The tmux monitor dashboard | No tmux on this host. |
| The watch daemon against a live Ralph | Requires a running Ralph loop. |
| The provider fallback chain firing | Requires two providers configured. The chain is present in the code and the priority order was read, not observed. |

Both reviewers named this as the gap that matters. It is the first open
item in section 4.

## 2. The gate: three rounds, two null-context reviewers

Both reviewers received **only** a claims sheet and the PNGs - no
repository, no source code, no internet. They were told explicitly that an
explicit REJECT was allowed and expected if the evidence did not hold up.
The claims sheet listed the claims under test, the mechanism of the
capture, and the list of what was **not** proven.

### Round 1 - REJECT (both reviewers)

| Reviewer | Verdict |
|---|---|
| A (rendered quality) | **REJECT** on claim 6. Only one priority value existed in the whole evidence, so "one priority vocabulary" was an unproven claim. Claim 1 partially contradicted: `claude`, `tmux` and `jq` were reported missing without a repair command. Claim 4 partially contradicted: `ralph --help` and `ralph --circuit-status` had neither markers, nor colour, nor a heading rule. Claims 2, 3 and 5 held. |
| B (buyer) | **REJECT** on claim 4: three visual families instead of one (`[OK]/[FEHLT]/[INFO]` markers, an unbracketed `FEHLER:` line, and plain grey shell output). Claims 1, 2, 3 and 5 supported, claim 6 partial. Trust calibration **45 %**. Buyer verdict: no on a live project, yes on a side project. |

Both reviewers named the same most valuable change: **an end-to-end run
with a real model**, which this host cannot produce. Both also named
concrete defects that could be fixed, and those were fixed.

### Round 2 - REJECT on claim 4 (reviewer A), claims largely covered (reviewer B)

| Reviewer | Verdict |
|---|---|
| A | **REJECT** on claim 4 again, with four measured contradictions: the provider table's `Verfuegbar` value started about three characters right of the values below it; the error path had no markers, no `->`, and its remedies were not coloured like the doctor's; `ralph --help` and `ralph --circuit-status` were still colourless, and `Usage:` was English. Claims 1, 2, 3 and 5 were covered by the images, claim 6 half. |
| B | No REJECT against the six claims as worded: four supported, two partial. An explicit **REJECT of the implicit core claim**: the images show a diagnostic and status surface, not a running orchestrator. Trust calibration **35 %**. Same buyer verdict, same most valuable change. |

### Round 3 - the delivered state

Round 3 judged the state this branch delivers, after the fixes of both
rounds. Its verdict is in section 4: the six claims of the claims sheet
are covered by the images, and the one thing the images still do not
prove - a run with a real model - stays open and stays first in the list.

## 3. What was fixed because of the gate

| Finding | Fix |
|---|---|
| `claude`, `tmux` and `jq` were reported missing without a way to install them | The doctor names an install command for every missing piece, and the command is the one of the platform the doctor runs on (`wsl --install` and `winget` on Windows, `brew`/`apt` elsewhere). |
| The failure was printed twice and the raw provider message was shown | `orchestrator_cli_client` raises `LlmError` with cause and remedy instead of printing; the service layer renders **one** block. |
| The absolute path of the missing provider wrapper was printed | `orchestrator_ui.display_path()` shortens every path: `~/.claude/commands/gemini-cli`, `.../nodejs/node.EXE`. |
| The progress line appeared after the error it caused | `error_block()` flushes stdout before writing to stderr. |
| Three visual families (`[OK]` markers, an unbracketed `FEHLER:`, plain shell output) | One shared format: fixed width markers, dotted columns, colour semantics, and the same headings with a rule - in the Python CLI and in `ralph-system/lib/circuit_breaker.sh`. |
| The error block's remedies were not recognisable as remedies | They are now marked with `->` and coloured like the doctor's remedy lines, and their values line up with the cause line. |
| The provider table's rows were not aligned with each other | One column width and one indent for every row of the table and of its footer. |
| Two languages across the product surface | The user-facing surface (`orchestrate`, `consolidator`, `ralph`) is German; `Usage:` became `Verwendung:`. The JSON memory interface stays English on purpose - it is a machine contract. |
| The plan mixed `(Prioritaet: HOCH)` and `(NEU)` | One vocabulary: `(Prioritaet: ...)`. `orchestrate add` writes `(Prioritaet: NEU)`. |
| `orchestrate template` promised a structure `orchestrate add` did not produce | `add` now creates `## Phase 1: Aufgaben`, the structure the template shows. |
| The provider table claimed `2M tokens` for `gemini-2.0-flash` | Corrected to `1.000.000 Token`, and the README and the architecture docs were corrected with it. |
| The daily call limit read like a provider quota | It is labelled as the tool's own boundary: `Aufrufe heute  0 / 10000 (eigene Grenze)`. |
| `Budget heute` named money, the value was a count | Renamed to `Aufrufe heute`. |
| `Prioritaet` meant the provider order in one place and the plan priority in another | The provider order is `Reihenfolge`, the plan priority stays `Prioritaet`. |
| The doctor put its verdict at the bottom, below 20 lines of checks | The verdict and the next step come first. |
| `ralph --circuit-status` showed `CLOSED` without saying what it meant | It now states whether the loop may continue. |
| A missing plan file was reported as a warning although the same command created it | It is informational. |
| The provider status gave no remedy when nothing was usable | It points at the installer. |
| The provider wrapper was never shipped or documented | `provider-clis/provider-cli.js` ships with the repository and is installed by `provider-clis/install.py`. The contract is in [provider-cli.md](provider-cli.md). |
| The README documented a 2M token window for a model with a 1M window, and called a Flash model "Gemini Pro" | Corrected in the English and the German half. |
| Modules had grown past the file size budget | Split into `orchestrator_session`, `orchestrator_daemon` and `orchestrator_providers`; every module in `src/` that this branch touches is now under 300 lines. |

Two regressions were found and fixed on the way, both of them the kind the
test suite did not catch: a helper that prints was wrapped in `print()` a
second time (the doctor printed a line reading `None`), and the plan
heading used a real umlaut while the rest of the CLI used the ASCII
transliteration. Both now have a test.

## 4. Still open

These are real and were **not** fixed in this branch.

| # | Severity | Finding |
|---|---|---|
| 1 | high | **No end-to-end run with a real model exists.** Both reviewers named this as the single most valuable change and as the actual barrier to installing the tool on a live project. Everything in the images is the diagnostic, status and help surface. |
| 2 | high | **The orchestrator never falls back.** `init`, `analyze`, `replan`, `stuck` and `summary` always use the Gemini wrapper; the automatic fallback to Qwen and Kimi exists only in the memory consolidator. |
| 3 | high | **The 1M context claim is not exercised.** The provider's window is 1M tokens, but the orchestrator sends the last 50 events and 10 knowledge entries - a typical prompt is a few thousand tokens. |
| 4 | high | **Ralph never logs events.** `events.jsonl` is written by `memory event` and by `orchestrate add` only. The loop itself never writes to it. |
| 5 | high | **The watch daemon's hints are never read by Ralph.** `.orchestrator_hints.md` is written by the daemon and read by `orchestrate hint`, but no file under `ralph-system/` opens it. |
| 6 | high | **macOS is broken in the execution loop.** `ralph_loop.sh` calls `timeout` and `date -Iseconds`, which come from GNU coreutils. `coreutils` is not in the prerequisites. |
| 7 | medium | **The German CLI output uses the ASCII transliteration** (`fuer`, `naechsten`, `Verfuegbar`) although the terminal renders umlauts. The project's documentation uses real umlauts, so the CLI is the odd one out. Migrating it touches every user-facing string and every test expectation - it is a deliberate, self-contained change that was not started here. |
| 8 | medium | **The provider's context windows are hardcoded constants.** Only the Gemini entry could be checked against the model documentation on this host; the Qwen and Kimi values are unverified here. |
| 9 | medium | **The orchestrator's own LLM calls are not budgeted.** The daily limit is only enforced on the consolidator path. |
| 10 | medium | **The Windows batch wrapper is refused.** On Windows the provider CLIs are installed as `.cmd` files, which cannot be started without a shell. Windows users need Git Bash or WSL for the LLM half. This is a deliberate safety trade-off, not an oversight. |
| 11 | low | The `MEMORY_CONTEXT` snippet in `docs/architecture.md` reads the context but never passes it to a prompt. |
| 12 | low | Two files were already over the 300 line budget before this branch and were not split here: `src/project_wizard.py` (334 lines) and `ralph-system/ralph_loop.sh` (735 lines). |

## 5. Reproducing this

```bash
# The offline journey, one PASS/FAIL line per criterion (no network, no LLM)
python3 provider-clis/install.py --help
bash scripts/run_proof.sh

# The diagnostic and the plan format
orchestrate doctor
orchestrate template
```

`scripts/run_proof.sh` covers 31 criteria: the memory interface, the
project wizard, the orchestrator commands, the consolidator, the provider
wrapper installation, the Ralph installation and the repository gates.

## 6. Environment of the measurement

- Windows 11, Windows Terminal (Cascadia Mono), 1920x1032 client area
- Python 3.14.2, Node.js v24.12.0, Git Bash 5.3.9
- No tmux, no jq, no Claude Code CLI, no provider CLI on the host
- Test suite: **353 passed, 6 skipped** - four skips are symlink guards
  that need privileges this Windows host does not grant, two are the
  provider wrapper round trip, which needs a directly executable provider
  binary (a POSIX situation; on Windows the provider is a batch file and
  is refused, see finding 10)
- Linter clean, public hygiene check clean (0 findings across 83 files)
