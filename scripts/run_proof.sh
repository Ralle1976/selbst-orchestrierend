#!/bin/bash
#
# Proof runner - exercises the documented user journey end to end and prints
# one PASS/FAIL line per acceptance criterion.
#
# The run is fully offline and hermetic: it works in a throwaway home and
# project directory, so it never touches the real ~/.claude-memory and never
# needs an LLM, a network or a subscription.
#
# Usage:  scripts/run_proof.sh [--keep]
#
# Exit code 0 means every criterion passed.

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
KEEP=0
[[ "${1:-}" == "--keep" ]] && KEEP=1

detect_python() {
    local candidate
    for candidate in python3 python; do
        # `command -v` alone is not enough: some systems ship a python3 stub
        # that only prints an install hint and exits non-zero.
        if command -v "$candidate" > /dev/null 2>&1 && "$candidate" --version > /dev/null 2>&1; then
            echo "$candidate"
            return 0
        fi
    done
    return 1
}

PY="$(detect_python)"
if [[ -z "$PY" ]]; then
    echo "ERROR: no working python3/python interpreter found in PATH" >&2
    exit 127
fi

WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/selbst-orchestrierend-proof.XXXXXX")"
export HOME="$WORK_DIR/home"
export USERPROFILE="$HOME"
export ORCHESTRATOR_MEMORY_DIR="$HOME/.claude-memory"
export ORCHESTRATOR_CLI_DIR="$HOME/.claude/commands"
export RALPH_HOME="$HOME/.ralph"
export RALPH_BIN_DIR="$HOME/.local/bin"
mkdir -p "$HOME" "$ORCHESTRATOR_MEMORY_DIR" "$ORCHESTRATOR_CLI_DIR" "$RALPH_BIN_DIR"
PROJECT_DIR="$WORK_DIR/project"
mkdir -p "$PROJECT_DIR"

PASSED=0
FAILED=0

check() {
    local label=$1
    shift
    if "$@" > "$WORK_DIR/last_output.txt" 2>&1; then
        printf 'PASS  %s\n' "$label"
        PASSED=$((PASSED + 1))
    else
        printf 'FAIL  %s\n' "$label"
        sed 's/^/        | /' "$WORK_DIR/last_output.txt" | head -5
        FAILED=$((FAILED + 1))
    fi
}

assert_contains() {
    local label=$1
    local needle=$2
    local haystack=$3
    if [[ "$haystack" == *"$needle"* ]]; then
        printf 'PASS  %s\n' "$label"
        PASSED=$((PASSED + 1))
    else
        printf 'FAIL  %s (expected to contain: %s)\n' "$label" "$needle"
        FAILED=$((FAILED + 1))
    fi
}

cd "$PROJECT_DIR" || exit 1

echo "=============================================================="
echo " Proof: selbst-orchestrierend - documented user journey"
echo "=============================================================="
echo

# --- 1. Memory interface ----------------------------------------------------
echo "--- memory interface ---"
OUT="$($PY "$REPO_ROOT/src/memory_interface.py" write "arch" "Gemini=Strategie, Claude=Execution" 2>&1)"
assert_contains "memory write returns success" '"success": true' "$OUT"

OUT="$($PY "$REPO_ROOT/src/memory_interface.py" read "arch" 2>&1)"
assert_contains "memory read returns the stored value" 'Gemini=Strategie' "$OUT"

OUT="$($PY "$REPO_ROOT/src/memory_interface.py" read "unknown-key" 2>&1)"
assert_contains "memory read of an unknown key fails cleanly" '"success": false' "$OUT"

$PY "$REPO_ROOT/src/memory_interface.py" event '{"action":"setup","task":"proof"}' > /dev/null 2>&1
OUT="$($PY "$REPO_ROOT/src/memory_interface.py" context 500 2>&1)"
assert_contains "memory context includes the logged event" 'setup' "$OUT"

OUT="$($PY "$REPO_ROOT/src/memory_interface.py" status 2>&1)"
assert_contains "memory status reports the event count" '"event_count": 1' "$OUT"
echo

# --- 2. Project wizard ------------------------------------------------------
echo "--- project wizard ---"
OUT="$($PY "$REPO_ROOT/src/project_wizard.py" templates 2>&1)"
assert_contains "wizard lists the REST API template" 'REST API Service' "$OUT"

OUT="$($PY "$REPO_ROOT/src/project_wizard.py" quick "Build a REST API for booking with auth" 2>&1)"
assert_contains "wizard quick mode reports success" 'Quick Setup erstellt' "$OUT"

check "wizard wrote PROMPT.md" test -s "$PROJECT_DIR/PROMPT.md"
check "wizard wrote @fix_plan.md" test -s "$PROJECT_DIR/@fix_plan.md"
OUT="$(cat "$PROJECT_DIR/@fix_plan.md" 2>&1)"
assert_contains "generated plan contains unchecked tasks" '- [ ]' "$OUT"
echo

# --- 2b. Self test (offline, without a model) ------------------------------
echo "--- selftest ---"
OUT="$($PY "$REPO_ROOT/src/gemini_orchestrator.py" selftest 2>&1)"
assert_contains "selftest runs the core loop offline" "ERGEBNIS: alle" "$OUT"
assert_contains "selftest checks the plan priorities" "der Plan traegt Prioritaeten" "$OUT"
echo

# --- 3. Orchestrator --------------------------------------------------------
echo "--- orchestrator ---"
OUT="$($PY "$REPO_ROOT/src/gemini_orchestrator.py" next 2>&1)"
assert_contains "orchestrate next reports the open task count" 'offen' "$OUT"

OUT="$($PY "$REPO_ROOT/src/gemini_orchestrator.py" add "Benutzerprofil-Bearbeitung ergaenzen" 2>&1)"
assert_contains "orchestrate add accepts a new task" 'hinzugefuegt' "$OUT"

OUT="$(cat "$PROJECT_DIR/@fix_plan.md" 2>&1)"
assert_contains "added task uses the plan's priority vocabulary" '(Prioritaet: NEU)' "$OUT"

$PY "$REPO_ROOT/src/gemini_orchestrator.py" add "Benutzerprofil-Bearbeitung ergaenzen" > /dev/null 2>&1
check "duplicate task is rejected" test "$?" -ne 0

OUT="$($PY "$REPO_ROOT/src/gemini_orchestrator.py" analyze 2>&1)"
RC=$?
check "orchestrate analyze fails loudly without an LLM" test "$RC" -ne 0
echo

# --- 4. Multi-provider consolidator ----------------------------------------
echo "--- multi-provider consolidator ---"
OUT="$($PY "$REPO_ROOT/src/multi_provider_consolidator.py" status 2>&1)"
assert_contains "consolidator status lists the providers" 'GEMINI' "$OUT"

$PY "$REPO_ROOT/src/memory_interface.py" consolidate > /dev/null 2>&1
$PY "$REPO_ROOT/src/multi_provider_consolidator.py" run > /dev/null 2>&1
check "consolidator run fails loudly without a provider CLI" test "$?" -ne 0
echo

# --- 4b. Provider wrapper --------------------------------------------------
echo "--- provider wrapper ---"
OUT="$($PY "$REPO_ROOT/src/gemini_orchestrator.py" doctor 2>&1)"
assert_contains "doctor names the missing provider wrapper" 'gemini-cli' "$OUT"
assert_contains "doctor names the remedy" 'provider-clis/install.py' "$OUT"

OUT="$($PY "$REPO_ROOT/provider-clis/install.py" --dir "$ORCHESTRATOR_CLI_DIR" 2>&1)"
assert_contains "provider wrapper install succeeds" 'Provider-Wrapper installiert' "$OUT"
check "gemini wrapper was installed" test -f "$ORCHESTRATOR_CLI_DIR/gemini-cli"
check "qwen wrapper was installed" test -f "$ORCHESTRATOR_CLI_DIR/qwen-cli"
check "kimi wrapper was installed" test -f "$ORCHESTRATOR_CLI_DIR/kimi-cli"
echo

# --- 5. Ralph installation --------------------------------------------------
echo "--- ralph installation ---"
OUT="$("$REPO_ROOT/ralph-system/install.sh" --home "$RALPH_HOME" --bin "$RALPH_BIN_DIR" 2>&1)"
assert_contains "install.sh completes" 'Ralph installed' "$OUT"
check "ralph wrapper was created" test -x "$RALPH_BIN_DIR/ralph"
check "ralph library was installed" test -f "$RALPH_HOME/lib/circuit_breaker.sh"

OUT="$("$RALPH_BIN_DIR/ralph" --help 2>&1)"
assert_contains "ralph --help runs (library sources resolve)" 'Ralph Loop fuer Claude Code' "$OUT"

OUT="$("$RALPH_BIN_DIR/ralph" --circuit-status 2>&1)"
assert_contains "circuit breaker state is readable" 'Zustand' "$OUT"
echo

# --- 6. Repository gates ----------------------------------------------------
echo "--- repository gates ---"
OUT="$(cd "$REPO_ROOT" && $PY scripts/check_public_hygiene.py 2>&1)"
assert_contains "public hygiene check reports zero findings" '0 findings' "$OUT"

OUT="$(cd "$REPO_ROOT" && $PY -m pytest 2>&1 | tail -1)"
assert_contains "test suite is green" 'passed' "$OUT"

OUT="$(cd "$REPO_ROOT" && $PY -m ruff check . 2>&1 | tail -1)"
assert_contains "linter is clean" 'All checks passed' "$OUT"
echo

echo "=============================================================="
printf ' RESULT: %d passed, %d failed\n' "$PASSED" "$FAILED"
echo "=============================================================="

if [[ $KEEP -eq 1 ]]; then
    echo "Workdir kept: $WORK_DIR"
else
    rm -rf "$WORK_DIR"
fi

[[ $FAILED -eq 0 ]] || exit 1
exit 0
