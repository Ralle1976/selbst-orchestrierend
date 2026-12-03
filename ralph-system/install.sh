#!/bin/bash
#
# Ralph installer - offline, idempotent, no sudo required.
#
# Installs the Ralph scripts and templates into $RALPH_HOME (default ~/.ralph)
# and creates thin wrappers in $RALPH_BIN_DIR (default ~/.local/bin):
#   ralph, ralph-monitor, ralph-setup, ralph-import
#
# Usage: ./install.sh [--home DIR] [--bin DIR]

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RALPH_HOME="${RALPH_HOME:-$HOME/.ralph}"
RALPH_BIN_DIR="${RALPH_BIN_DIR:-$HOME/.local/bin}"

while [[ $# -gt 0 ]]; do
    case $1 in
        --home)
            [[ -n "${2:-}" ]] || { echo "Error: --home requires a directory" >&2; exit 1; }
            RALPH_HOME="$2"
            shift 2
            ;;
        --bin)
            [[ -n "${2:-}" ]] || { echo "Error: --bin requires a directory" >&2; exit 1; }
            RALPH_BIN_DIR="$2"
            shift 2
            ;;
        -h|--help)
            echo "Usage: $0 [--home DIR] [--bin DIR]"
            exit 0
            ;;
        *)
            echo "Unknown option: $1" >&2
            exit 1
            ;;
    esac
done

echo "Installing Ralph"
echo "  source:  $SCRIPT_DIR"
echo "  home:    $RALPH_HOME"
echo "  bin:     $RALPH_BIN_DIR"

for required in ralph_loop.sh ralph_monitor.sh ralph_import.sh setup.sh lib/response_analyzer.sh lib/circuit_breaker.sh; do
    if [[ ! -f "$SCRIPT_DIR/$required" ]]; then
        echo "ERROR: missing source file: $SCRIPT_DIR/$required" >&2
        exit 1
    fi
done

mkdir -p "$RALPH_HOME/lib" "$RALPH_HOME/templates" "$RALPH_BIN_DIR"

cp "$SCRIPT_DIR/ralph_loop.sh" "$SCRIPT_DIR/ralph_monitor.sh" "$SCRIPT_DIR/ralph_import.sh" "$SCRIPT_DIR/setup.sh" "$RALPH_HOME/"
cp "$SCRIPT_DIR"/lib/*.sh "$RALPH_HOME/lib/"
cp -r "$SCRIPT_DIR"/templates/. "$RALPH_HOME/templates/"
chmod +x "$RALPH_HOME"/*.sh

write_wrapper() {
    local name=$1
    local target=$2
    # Escape the path for the double-quoted exec argument, so a quote or a
    # backslash in RALPH_HOME cannot produce a broken wrapper.
    local escaped=${target//\\/\\\\}
    escaped=${escaped//\"/\\\"}
    printf '#!/bin/bash\nexec "%s" "$@"\n' "$escaped" > "$RALPH_BIN_DIR/$name"
    chmod +x "$RALPH_BIN_DIR/$name"
}

write_wrapper ralph "$RALPH_HOME/ralph_loop.sh"
write_wrapper ralph-monitor "$RALPH_HOME/ralph_monitor.sh"
write_wrapper ralph-setup "$RALPH_HOME/setup.sh"
write_wrapper ralph-import "$RALPH_HOME/ralph_import.sh"

echo ""
echo "Ralph installed."
echo "Make sure $RALPH_BIN_DIR is in your PATH:"
echo "  export PATH=\"$RALPH_BIN_DIR:\$PATH\""
echo ""
echo "Next steps:"
echo "  1. ralph-setup my-project && cd my-project"
echo "  2. ralph --monitor"
