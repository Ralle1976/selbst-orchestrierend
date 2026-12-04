#!/bin/bash
# Stagnation circuit breaker for the Ralph loop.
#
# State file (single line JSON, numeric/internal values only):
#   {"state":"CLOSED","no_progress":0,"errors":0,"loops":0}
# History file: one JSON line per recorded loop.
#
# Contract used by ralph_loop.sh:
#   should_halt_execution   -> exit 0 means "halt the loop"
#   record_loop_result ...  -> exit 0 means "continue", non-zero means "tripped"

CIRCUIT_BREAKER_STATE_FILE="${CIRCUIT_BREAKER_STATE_FILE:-.circuit_breaker_state}"
CIRCUIT_BREAKER_HISTORY_FILE="${CIRCUIT_BREAKER_HISTORY_FILE:-.circuit_breaker_history}"
CIRCUIT_BREAKER_THRESHOLD="${CIRCUIT_BREAKER_THRESHOLD:-3}"

cb_field() {
    local key=$1
    local fallback=$2
    local value=""
    if [[ -f "$CIRCUIT_BREAKER_STATE_FILE" ]]; then
        # The state value is JSON-quoted, numbers are not: strip an optional quote.
        value=$(sed -n "s/.*\"$key\"[[:space:]]*:[[:space:]]*\"\{0,1\}\([A-Za-z0-9_]*\).*/\1/p" \
            "$CIRCUIT_BREAKER_STATE_FILE" | head -1)
    fi
    echo "${value:-$fallback}"
}

cb_write_state() {
    local state=$1
    local no_progress=$2
    local errors=$3
    local loops=$4
    printf '{"state":"%s","no_progress":%d,"errors":%d,"loops":%d}\n' \
        "$state" "$no_progress" "$errors" "$loops" > "$CIRCUIT_BREAKER_STATE_FILE"
}

init_circuit_breaker() {
    if [[ ! -f "$CIRCUIT_BREAKER_STATE_FILE" ]]; then
        cb_write_state "CLOSED" 0 0 0
    fi
}

should_halt_execution() {
    local state
    state=$(cb_field state "CLOSED")
    [[ "$state" == "OPEN" ]]
}

record_loop_result() {
    local loop_count=${1:-0}
    local files_changed=${2:-0}
    local has_errors=${3:-false}
    local output_length=${4:-0}

    # Sanitise each value in place: the loop variable of a for loop is a copy,
    # so writing back into it would leave the caller's variables untouched and
    # let a non-numeric value reach the arithmetic below.
    [[ "$files_changed" =~ ^[0-9]+$ ]] || files_changed=0
    [[ "$output_length" =~ ^[0-9]+$ ]] || output_length=0

    local state no_progress errors loops
    state=$(cb_field state "CLOSED")
    no_progress=$(cb_field no_progress 0)
    errors=$(cb_field errors 0)
    loops=$(cb_field loops 0)
    [[ "$no_progress" =~ ^[0-9]+$ ]] || no_progress=0
    [[ "$errors" =~ ^[0-9]+$ ]] || errors=0
    [[ "$loops" =~ ^[0-9]+$ ]] || loops=0

    loops=$((loops + 1))

    if [[ "$has_errors" == "true" ]]; then
        errors=$((errors + 1))
    else
        errors=0
    fi

    # No file changes and non-trivial output = no measurable progress.
    if [[ "$files_changed" -eq 0 ]] && [[ "$output_length" -gt 0 ]]; then
        no_progress=$((no_progress + 1))
    else
        no_progress=0
    fi

    if [[ "$errors" -ge "$CIRCUIT_BREAKER_THRESHOLD" ]] || [[ "$no_progress" -ge "$CIRCUIT_BREAKER_THRESHOLD" ]]; then
        state="OPEN"
    fi

    cb_write_state "$state" "$no_progress" "$errors" "$loops"
    printf '{"loop":%s,"files_changed":%s,"has_errors":%s,"output_length":%s,"no_progress":%s,"errors":%s,"state":"%s"}\n' \
        "$loop_count" "$files_changed" "$has_errors" "$output_length" "$no_progress" "$errors" "$state" \
        >> "$CIRCUIT_BREAKER_HISTORY_FILE"

    # Contract: exit 0 = keep going, non-zero = breaker tripped.
    [[ "$state" != "OPEN" ]]
}

reset_circuit_breaker() {
    local reason=${1:-"manual reset"}
    cb_write_state "CLOSED" 0 0 0
    printf '{"action":"reset","reason":"%s"}\n' "$(printf '%s' "$reason" | tr -d '"\\')" \
        >> "$CIRCUIT_BREAKER_HISTORY_FILE"
    echo "Circuit breaker reset: $reason"
}

show_circuit_status() {
    init_circuit_breaker
    local state no_progress errors loops
    state=$(cb_field state "CLOSED")
    no_progress=$(cb_field no_progress 0)
    errors=$(cb_field errors 0)
    loops=$(cb_field loops 0)
    echo "Circuit breaker status"
    echo "  state:       $state"
    echo "  loops:       $loops"
    echo "  no_progress: $no_progress (threshold $CIRCUIT_BREAKER_THRESHOLD)"
    echo "  errors:      $errors (threshold $CIRCUIT_BREAKER_THRESHOLD)"
    if [[ -f "$CIRCUIT_BREAKER_HISTORY_FILE" ]]; then
        echo "  history:     $(wc -l < "$CIRCUIT_BREAKER_HISTORY_FILE") entries"
    fi
}
