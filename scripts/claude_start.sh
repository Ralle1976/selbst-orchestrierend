#!/bin/bash
#
# Claude Multi-Agent System - Unified Startup Script
#
# Startet alle Komponenten mit einem Befehl:
# - Gemini Memory Daemon (Hintergrund)
# - Prüft Provider-Status
# - Lädt letzten Kontext
# - Optional: Ralph im Projekt
#
# Usage:
#   ./claude_start.sh              # Nur System starten
#   ./claude_start.sh --ralph      # System + Ralph Loop
#   ./claude_start.sh --status     # Nur Status anzeigen
#   ./claude_start.sh --stop       # Daemons stoppen

set -e

# Pfade
# Der Orchestrator liest ORCHESTRATOR_MEMORY_DIR; dieser Einstiegspunkt muss
# dasselbe Verzeichnis benutzen, sonst laufen Daemon und CLI auf getrennten
# Zuständen.
MEMORY_DIR="${ORCHESTRATOR_MEMORY_DIR:-$HOME/.claude-memory}"
DAEMON_PID_FILE="$MEMORY_DIR/.consolidator.pid"
ORCHESTRATOR="$MEMORY_DIR/gemini_orchestrator.py"
CONSOLIDATOR="$MEMORY_DIR/multi_provider_consolidator.py"
MEMORY_INTERFACE="$MEMORY_DIR/memory_interface.py"

# Python-Interpreter: python3 fehlt auf manchen Installationen (Windows,
# conda), python ist dort der uebliche Name. Die Suche erfolgt erst, wenn
# wirklich ein Python-Prozess gestartet wird, damit --help ohne Python läuft.
PYTHON=""

resolve_python() {
    if [[ -n "$PYTHON" ]]; then
        return 0
    fi
    if command -v python3 > /dev/null 2>&1; then
        PYTHON="python3"
    elif command -v python > /dev/null 2>&1; then
        PYTHON="python"
    else
        echo "FEHLER: kein python3/python im PATH gefunden" >&2
        exit 127
    fi
}

# Farben
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
RED='\033[0;31m'
NC='\033[0m'

log() {
    echo -e "${BLUE}[$(date '+%H:%M:%S')]${NC} $1"
}

success() {
    echo -e "${GREEN}✓${NC} $1"
}

warn() {
    echo -e "${YELLOW}⚠${NC} $1"
}

error() {
    echo -e "${RED}✗${NC} $1"
}

# Banner
show_banner() {
    echo ""
    echo -e "${BLUE}╔═══════════════════════════════════════════════════════════╗${NC}"
    echo -e "${BLUE}║${NC}     🧠 Claude Multi-Agent System with Gemini Orchestrator  ${BLUE}║${NC}"
    echo -e "${BLUE}╚═══════════════════════════════════════════════════════════╝${NC}"
    echo ""
}

# PID-Datei sicher lesen: nur positive Ganzzahlen, sonst leer
read_pid_file() {
    local pid_file="$1"
    local raw
    raw=$(cat "$pid_file" 2>/dev/null | tr -d '[:space:]')
    if [[ "$raw" =~ ^[0-9]{1,7}$ ]] && [[ "$raw" -gt 1 ]]; then
        echo "$raw"
    fi
}

# Daemon starten
start_daemon() {
    resolve_python
    if [ -f "$DAEMON_PID_FILE" ]; then
        OLD_PID=$(read_pid_file "$DAEMON_PID_FILE")
        if [[ -n "$OLD_PID" ]] && kill -0 "$OLD_PID" 2>/dev/null; then
            log "Consolidator Daemon läuft bereits (PID: $OLD_PID)"
            return 0
        fi
        rm -f "$DAEMON_PID_FILE"
    fi

    log "Starte Consolidator Daemon..."
    nohup "$PYTHON" "$CONSOLIDATOR" daemon > "$MEMORY_DIR/consolidator.log" 2>&1 &
    echo $! > "$DAEMON_PID_FILE"
    success "Daemon gestartet (PID: $!)"
}

# Daemon stoppen
stop_daemon() {
    if [ -f "$DAEMON_PID_FILE" ]; then
        PID=$(read_pid_file "$DAEMON_PID_FILE")
        if [[ -z "$PID" ]]; then
            rm -f "$DAEMON_PID_FILE"
            warn "PID-Datei ungültig - Signal abgelehnt"
            return 0
        fi
        if kill -0 "$PID" 2>/dev/null; then
            kill "$PID"
            rm -f "$DAEMON_PID_FILE"
            success "Daemon gestoppt (PID: $PID)"
        else
            rm -f "$DAEMON_PID_FILE"
            warn "Daemon war nicht aktiv"
        fi
    else
        warn "Kein Daemon PID gefunden"
    fi
}

# Provider-Status prüfen
check_providers() {
    resolve_python
    log "Prüfe Provider-Status..."
    "$PYTHON" "$CONSOLIDATOR" status 2>/dev/null | grep -E "(GEMINI|QWEN|KIMI|Available)" || true
}

# Letzten Kontext laden
load_context() {
    resolve_python
    log "Lade letzten Kontext..."

    CONTEXT=$("$PYTHON" "$MEMORY_INTERFACE" context 2000 2>/dev/null || echo "")

    if [ -n "$CONTEXT" ] && [ "$CONTEXT" != "" ]; then
        echo ""
        echo -e "${YELLOW}═══ Letzter Kontext ═══${NC}"
        echo "$CONTEXT" | head -20
        if [ $(echo "$CONTEXT" | wc -l) -gt 20 ]; then
            echo "... (gekürzt)"
        fi
        echo -e "${YELLOW}════════════════════════${NC}"
    else
        log "Kein vorheriger Kontext gefunden"
    fi
}

# Memory-Status
show_status() {
    resolve_python
    log "Memory-Status:"
    "$PYTHON" "$MEMORY_INTERFACE" status 2>/dev/null || echo "  (nicht verfügbar)"
    echo ""
    check_providers
}

# Event loggen (für Hooks)
log_event() {
    resolve_python
    local event_json="$1"
    "$PYTHON" "$MEMORY_INTERFACE" event "$event_json" 2>/dev/null || true
}

# Nächste Aktion empfehlen
suggest_next() {
    resolve_python
    echo ""
    log "Empfohlene nächste Aktion:"
    "$PYTHON" "$ORCHESTRATOR" next 2>/dev/null || echo "  orchestrator nicht verfügbar"
}

# Watch-Daemon starten
start_watch() {
    resolve_python
    WATCH_PID_FILE="$MEMORY_DIR/.orchestrator_watch.pid"

    OLD_PID=$("$PYTHON" "$ORCHESTRATOR" watch --status 2>/dev/null | head -1)
    if [[ -n "$OLD_PID" ]] && [[ "$OLD_PID" =~ ^[0-9]+$ ]] && kill -0 "$OLD_PID" 2>/dev/null; then
        log "Watch Daemon läuft bereits (PID: $OLD_PID)"
        return 0
    fi

    log "Starte Orchestrator Watch Daemon..."
    nohup "$PYTHON" "$ORCHESTRATOR" watch > "$MEMORY_DIR/orchestrator_watch.log" 2>&1 &
    success "Watch Daemon gestartet (PID: $!)"
}

# Watch-Daemon stoppen
stop_watch() {
    resolve_python
    "$PYTHON" "$ORCHESTRATOR" watch --stop 2>/dev/null || true
}

# Ralph starten
start_ralph() {
    if [ ! -f "PROMPT.md" ] && [ ! -f "@fix_plan.md" ]; then
        warn "Kein Ralph-Projekt im aktuellen Verzeichnis"
        echo ""
        echo "Optionen:"
        echo "  1. Neues Projekt erstellen:"
        echo "     $PYTHON $ORCHESTRATOR init 'Deine Aufgabe'"
        echo ""
        echo "  2. Mit ralph-setup:"
        echo "     ralph-setup mein-projekt && cd mein-projekt"
        return 1
    fi

    # Starte Watch-Daemon automatisch
    start_watch

    log "Starte Ralph Loop..."
    ralph --monitor
}

# Hauptlogik
main() {
    mkdir -p "$MEMORY_DIR"

    case "${1:-}" in
        --stop)
            stop_daemon
            stop_watch
            exit 0
            ;;
        --status)
            show_banner
            show_status
            exit 0
            ;;
        --ralph)
            show_banner
            start_daemon
            load_context
            start_ralph
            ;;
        --event)
            # Für Hook-Integration
            log_event "$2"
            exit 0
            ;;
        --help|-h)
            echo "Claude Multi-Agent System Startup"
            echo ""
            echo "Usage: $0 [OPTION]"
            echo ""
            echo "Optionen:"
            echo "  (keine)      System starten, Kontext laden"
            echo "  --ralph      System + Ralph Loop starten"
            echo "  --status     Nur Status anzeigen"
            echo "  --stop       Daemons stoppen"
            echo "  --event JSON Event loggen (für Hooks)"
            echo "  --help       Diese Hilfe"
            exit 0
            ;;
        *)
            show_banner
            start_daemon
            echo ""
            check_providers
            echo ""
            load_context
            suggest_next
            echo ""
            success "System bereit!"
            echo ""
            echo "Nächste Schritte:"
            echo "  • Neue Aufgabe:  $PYTHON $ORCHESTRATOR init 'Beschreibung'"
            echo "  • Ralph starten: ./claude_start.sh --ralph"
            echo "  • Analyse:       $PYTHON $ORCHESTRATOR analyze"
            echo ""
            ;;
    esac
}

main "$@"
