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
  Result: **33 criteria, 33 passed, 0 failed**.

### The eight scenes

| # | File | Shows |
|---|------|-------|
| 1 | `01-doctor.png` | `orchestrate doctor` on a fresh installation |
| 2 | `02-session.png` | `orchestrate next`, `orchestrate add`, the resulting plan file |
| 3 | `03-error.png` | `orchestrate analyze` without a provider - the failure path |
| 4 | `04-providers.png` | `consolidator status` - the provider table |
| 5 | `05-ralph.png` | `ralph --help` |
| 6 | `06-circuit.png` | `ralph --circuit-status` - the stagnation breaker |
| 7 | `07-template.png` | `orchestrate template` - the plan format |
| 8 | `08-selftest.png` | `orchestrate selftest` - the core loop, offline |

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
| The quality of a plan written by a real model | No provider account, no credits, no network. The orchestrator's own code around the model call (prompt building, marker extraction, validation, plan writing, task counting) is real and is exercised in scene 8 against a stand-in that ships with the repository. What the stand-in cannot show is the quality of the plan a real model would write. |
| The Ralph -> Claude Code loop | No Claude Code CLI on this host. `ralph --help`, the installer and the circuit breaker were exercised. |
| The tmux monitor dashboard | No tmux on this host. |
| The watch daemon against a live Ralph | Requires a running Ralph loop. |
| The provider fallback chain firing | Requires two providers configured. The chain is present in the code and the priority order was read, not observed. |

Both reviewers named this as the gap that matters, and it is the reason
`orchestrate selftest` exists: the core loop is now checkable on any
machine, without an account and without a model. What is still missing is a
run against a **real** model.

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

### Round 3 - the selftest arrives

| Reviewer | Verdict |
|---|---|
| A | Five of six claims supported. Claim 4 still rejected in its strong form, with a finding that mattered more than the claim: **the `ralph` screenshots were taken from a stale installed copy** - the demo home runs the scripts that `install.sh` had copied, not the ones in the repository. The reviewer was right, and the images had been evidence of the wrong code. Further findings: the doctor checked only `gemini-cli` although the chain has three providers, `Naechster Schritt:` was printed in plain white without the `->` that every other remedy carries, Node.js was shown as a path instead of a version, and the `ralph` example comments did not line up. |
| B | Claims 2, 3, 5 and 6 supported, claims 1 and 4 partial. Trust calibration **40 %**. Most valuable change: **ship the provider contract stand-in and an `orchestrate selftest`**, so the core loop is checkable offline. The buyer verdict stayed "no on a live project, yes on a side project". |

That round produced `provider-clis/fake-provider.js` and `orchestrate
selftest`, and it changed the capture procedure: the demo installation is
refreshed from the current source before every capture, and the self test
now runs the repository code, not a copy.

### Round 4 - the verdict on the delivered state

| Reviewer | Verdict |
|---|---|
| A | **No REJECT.** Five of seven claims fully supported, two partially. "Kein Claim ist widerlegt." Conditional release with three render corrections: a column offset of one cell in the provider table, a mismatch between the number of green lines and the stated number of criteria, and the `ralph` title being the only yellow heading in the product. Buyer verdict: yes as a pilot in an uncritical repository, no in a production project. Most valuable change: a reproducible end-to-end run with a real provider and a real `claude` CLI. |
| B | Claims 1, 3, 5 and 6 supported, claims 2, 4 and 7 partial. Trust calibration **55 %** (up from 40 %). Buyer verdict: no on a live project, yes on a side project. |

**Where the two reviewers disagree in round 4:** B rejects claim 2 because
the cause line "would say *gefunden*", the opposite of the state. The image
says `Provider-CLI 'gemini-cli' nicht gefunden` - the reviewer dropped the
"nicht" in the quote. The claim is therefore not refuted, but the finding
that a failure message can be misread that easily is fair, and the text was
made more explicit rather than defended.

**After round 4** the three render corrections the reviewers named were
applied and the affected scenes were recorded again: the provider table
now has one column width, the self test separates its criteria from the
output of the run, and the `ralph` title is a heading like every other
heading. The round 4 verdict therefore describes the state one step before
the delivered one; the corrections themselves are in section 3.

**What the rounds add up to.** The gate went from REJECT (round 1), over
REJECT on one claim (round 2) and REJECT on one claim plus a finding about
stale evidence (round 3), to **no REJECT with a conditional release** (round
4). The two things both reviewers still name as the missing piece are the
same: a run against a **real** model and a real `claude` CLI. That is
finding 1 in section 4, and this host cannot produce it.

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
| The `ralph` screenshots showed a stale installed copy | The demo installation is refreshed from the current source before every capture, and `orchestrate selftest` runs the repository code instead of a copy. |
| The doctor checked only `gemini-cli`, although the chain has three providers | The doctor checks `gemini-cli`, `qwen-cli` and `kimi-cli`. |
| The Windows hint for tmux installed WSL, not tmux | The hint now names both steps: `wsl --install`, then `sudo apt install tmux` inside the distribution. |
| `Naechster Schritt:` was printed in plain white, unlike every other remedy | It is a remedy line now, with the `->` and the colour of the others. |
| The doctor summary counted only the mandatory checks | It names the optional pieces as well: `1 Pflichtpruefung fehlgeschlagen, 6 optionale Teile fehlen`. |
| Node.js was shown as the path of the binary | It shows the version, like Python. |
| The provider table used two different column widths | One width for the whole screen, including the footer. |
| The provider status listed broken providers without a remedy | It points at the installer. |
| The `ralph` title was the only yellow heading in the product | It is a heading like every other heading, and the section headings use the cyan of the remedy lines. |
| The `ralph --help` comments did not line up | They all start in the same column. |
| The self test mixed its criteria with the output of the run it judges | The criteria are collected first and printed under their own heading, so the count is unambiguous. |
| The error block indented its details differently from every other remedy | The details sit in the same text column as the marker's message. |

Two regressions were found and fixed on the way, both of them the kind the
test suite did not catch: a helper that prints was wrapped in `print()` a
second time (the doctor printed a line reading `None`), and the plan
heading used a real umlaut while the rest of the CLI used the ASCII
transliteration. Both now have a test.

## 4. Still open

These are real and were **not** fixed in this branch.

| # | Severity | Finding |
|---|---|---|
| 1 | high | **No end-to-end run with a real model exists.** `orchestrate selftest` proves the core loop offline against the bundled stand-in, and the reviewers accept that as proof of the mechanism - but both still name the same missing piece: a run against a **real** provider and a real `claude` CLI. Until that exists, the images show the mechanism and the diagnosis, not the product working with real models. |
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

# The diagnostic, the plan format and the offline self test
orchestrate doctor
orchestrate template
orchestrate selftest
```

`scripts/run_proof.sh` covers 33 criteria: the memory interface, the
project wizard, the offline self test, the orchestrator commands, the
consolidator, the provider wrapper installation, the Ralph installation and
the repository gates.

## 6. Environment of the measurement

- Windows 11, Windows Terminal (Cascadia Mono), 1920x1032 client area
- Python 3.14.2, Node.js v24.12.0, Git Bash 5.3.9
- No tmux, no jq, no Claude Code CLI, no provider CLI on the host
- Test suite: **354 passed, 6 skipped** - four skips are symlink guards
  that need privileges this Windows host does not grant, two are the
  provider wrapper round trip, which needs a directly executable provider
  binary (a POSIX situation; on Windows the provider is a batch file and
  is refused, see finding 10)
- Linter clean, public hygiene check clean (0 findings across 83 files)
