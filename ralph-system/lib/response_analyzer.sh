#!/bin/bash
# Response analyzer for the Ralph loop.
#
# Analyses one Claude Code output log and records deterministic exit signals.
# The signal file holds simple counters (no jq required):
#   {"test_only_loops":N,"done_signals":N,"completion_indicators":N}
#
# Sourced by ralph_loop.sh; all functions are side-effect free except the
# documented signal/analysis files in the current project directory.

EXIT_SIGNALS_FILE="${EXIT_SIGNALS_FILE:-.exit_signals}"
RESPONSE_ANALYSIS_FILE="${RESPONSE_ANALYSIS_FILE:-.response_analysis}"
SIGNAL_WINDOW=5

# Read a numeric field from the signal file without jq.
exit_signal_count() {
    local key=$1
    local value
    value=$(sed -n "s/.*\"$key\"[[:space:]]*:[[:space:]]*\([0-9]\{1,9\}\).*/\1/p" "$EXIT_SIGNALS_FILE" 2>/dev/null | head -1)
    if [[ -z "$value" ]]; then
        echo 0
        return 0
    fi
    echo "$value"
}

# Write all three counters back, clamped to the sliding window.
write_exit_signals() {
    local test_loops=$1
    local done_signals=$2
    local completion=$3
    for value in "$test_loops" "$done_signals" "$completion"; do
        [[ "$value" =~ ^[0-9]+$ ]] || return 1
    done
    [[ "$test_loops" -gt "$SIGNAL_WINDOW" ]] && test_loops=$SIGNAL_WINDOW
    [[ "$done_signals" -gt "$SIGNAL_WINDOW" ]] && done_signals=$SIGNAL_WINDOW
    [[ "$completion" -gt "$SIGNAL_WINDOW" ]] && completion=$SIGNAL_WINDOW
    printf '{"test_only_loops":%d,"done_signals":%d,"completion_indicators":%d}\n' \
        "$test_loops" "$done_signals" "$completion" > "$EXIT_SIGNALS_FILE"
}

reset_exit_signals() {
    write_exit_signals 0 0 0
}

# Analyze the log of one loop. Writes "$RESPONSE_ANALYSIS_FILE" with flags.
analyze_response() {
    local output_file=$1
    local loop_count=${2:-0}
    local test_only=0
    local done_signal=0
    local completion=0

    if [[ ! -f "$output_file" ]]; then
        printf 'loop=%s\ntest_only=0\ndone_signal=0\ncompletion=0\n' "$loop_count" > "$RESPONSE_ANALYSIS_FILE"
        return 1
    fi

    local test_runs source_work
    test_runs=$(grep -ciE '(^|[^a-z])(pytest|npm (run )?test|jest|go test|cargo test|mvn test)([^a-z]|$)' "$output_file" 2>/dev/null || true)
    test_runs=${test_runs:-0}
    source_work=$(grep -ciE '(implemented|created|wrote|fixed|refactored|added .*file|updated .*code|implementiert|erstellt)' "$output_file" 2>/dev/null || true)
    source_work=${source_work:-0}

    if [[ "$test_runs" -ge 2 ]] && [[ "$source_work" -eq 0 ]]; then
        test_only=1
    fi

    if grep -qiE '\b(all tasks? (are )?(done|complete[d]?)|project complete|nothing left to do|alle aufgaben (sind )?(erledigt|fertig))\b' "$output_file" 2>/dev/null; then
        done_signal=1
    fi

    if grep -qiE '\b(all tests? pass(ed|ing)?|build (succeeded|successful)|no errors?|tests? green)\b' "$output_file" 2>/dev/null; then
        completion=1
    fi

    printf 'loop=%s\ntest_only=%d\ndone_signal=%d\ncompletion=%d\n' \
        "$loop_count" "$test_only" "$done_signal" "$completion" > "$RESPONSE_ANALYSIS_FILE"
    return 0
}

# Fold the current analysis into the sliding-window counters.
update_exit_signals() {
    local test_loops done_signals completion
    test_loops=$(exit_signal_count test_only_loops)
    done_signals=$(exit_signal_count done_signals)
    completion=$(exit_signal_count completion_indicators)

    if [[ -f "$RESPONSE_ANALYSIS_FILE" ]]; then
        if grep -q '^test_only=1$' "$RESPONSE_ANALYSIS_FILE"; then
            test_loops=$((test_loops + 1))
        else
            test_loops=0
        fi
        if grep -q '^done_signal=1$' "$RESPONSE_ANALYSIS_FILE"; then
            done_signals=$((done_signals + 1))
        else
            done_signals=0
        fi
        if grep -q '^completion=1$' "$RESPONSE_ANALYSIS_FILE"; then
            completion=$((completion + 1))
        else
            completion=0
        fi
    fi

    write_exit_signals "$test_loops" "$done_signals" "$completion"
}

log_analysis_summary() {
    local test_loops done_signals completion
    test_loops=$(exit_signal_count test_only_loops)
    done_signals=$(exit_signal_count done_signals)
    completion=$(exit_signal_count completion_indicators)
    log_status "INFO" "Response analysis - test_only:${test_loops} done:${done_signals} completion:${completion}"
}
