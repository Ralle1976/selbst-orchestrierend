# Self-Orchestrating Multi-Agent System / Selbst-Orchestrierendes Multi-Agent-System

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.8+](https://img.shields.io/badge/python-3.8+-blue.svg)](https://www.python.org/downloads/)
[![Bash 4.0+](https://img.shields.io/badge/bash-4.0+-green.svg)](https://www.gnu.org/software/bash/)

**A sophisticated multi-agent orchestration system where Gemini acts as the strategic brain, Claude executes tasks, and Ralph automates the development loop.**

**Ein ausgeklügeltes Multi-Agent-Orchestrierungssystem, bei dem Gemini als strategisches Gehirn fungiert, Claude Aufgaben ausführt und Ralph die Entwicklungsschleife automatisiert.**

---

## Table of Contents / Inhaltsverzeichnis

- [English Documentation](#english-documentation)
  - [Overview](#overview)
  - [Architecture](#architecture)
  - [Installation](#installation)
  - [Quick Start](#quick-start)
  - [Components](#components)
  - [Usage Guide](#usage-guide)
  - [Configuration](#configuration)
- [Deutsche Dokumentation](#deutsche-dokumentation)
  - [Übersicht](#übersicht)
  - [Architektur](#architektur)
  - [Installation](#installation-1)
  - [Schnellstart](#schnellstart)
  - [Komponenten](#komponenten)
  - [Nutzungsanleitung](#nutzungsanleitung)
  - [Konfiguration](#konfiguration)

---

# English Documentation

## Overview

This system solves a fundamental problem in AI-assisted development: **context loss**.

Traditional AI assistants forget everything between sessions. Claude Code, while powerful, has a limited context window (~200K tokens) that gets exhausted during complex projects.

**Our Solution:** Use Gemini's 1M token context as the "strategic brain" that:
- Remembers everything across sessions
- Plans and prioritizes tasks strategically
- Recognizes patterns and adjusts strategy
- Delegates execution to Claude (the best coder)

### Key Innovation

```
┌─────────────────────────────────────────────────────────────────┐
│  GEMINI (1M CONTEXT) = Strategic Brain                        │
│  • Keeps the provider's full context window available          │
│  • Generates PROMPT.md + @fix_plan.md                          │
│  • Prioritizes tasks, recognizes patterns                      │
│  • Adjusts strategy when problems occur                        │
└──────────────────────────┬──────────────────────────────────────┘
                           ↓
┌─────────────────────────────────────────────────────────────────┐
│  RALPH LOOP = Autonomous Execution                             │
│  • Reads PROMPT.md, works through @fix_plan.md                 │
│  • Circuit breaker, exit detection                             │
│  • Prevents infinite loops and API waste                       │
└──────────────────────────┬──────────────────────────────────────┘
                           ↓
┌─────────────────────────────────────────────────────────────────┐
│  CLAUDE = Executor                                              │
│  • Writes code, uses tools                                     │
│  • Logs events → back to Gemini                                │
│  • Best-in-class code generation                               │
└─────────────────────────────────────────────────────────────────┘
```

## Architecture

### Why This Works

| Aspect | Without Orchestrator | With Gemini Orchestrator |
|--------|---------------------|--------------------------|
| **Context** | Claude forgets after ~200K | Gemini retains 1M tokens |
| **Planning** | Claude improvises | Gemini plans strategically |
| **Patterns** | Not recognized | Gemini detects repetitions |
| **Adaptation** | Manual intervention needed | Automatic re-prioritization |
| **Errors** | Claude stuck → User must help | Gemini suggests alternatives |

### Component Interaction

```
User gives task
       ↓
orchestrate init "Build REST API"
       ↓
Gemini analyzes & generates PROMPT.md + @fix_plan.md
       ↓
ralph --monitor (autonomous loop)
       ↓
Claude executes tasks, logs events
       ↓
Events → ~/.claude-memory/events.jsonl
       ↓
Consolidator merges events every 5 min (Pro tier) / 15 min (free tier)
while its daemon runs
       ↓
On problems: orchestrate stuck "Description"
       ↓
After many tasks: orchestrate analyze
       ↓
Session end: orchestrate summary
```

## Installation

### Prerequisites

- Python 3.8+
- Bash 4.0+
- Node.js (runs the provider CLI wrappers)
- Claude Code CLI (`claude` on the PATH; Ralph runs it for every task)
- tmux (only needed for `ralph --monitor`)
- jq (optional - only the monitor dashboard reads it, and it falls back to defaults)

### Step 1: Clone Repository

```bash
git clone https://github.com/Ralle1976/selbst-orchestrierend.git
cd selbst-orchestrierend
```

### Step 2: Install Components

```bash
# Install Python dependencies
pip install --user -r requirements.txt

# Install Ralph globally (script ships with the repo)
cd ralph-system
./install.sh          # optional: --home DIR --bin DIR
cd ..

# Copy core files to Claude memory directory (all src/*.py, including the
# orchestrator_* modules, are plain modules - keep them together in one dir)
mkdir -p ~/.claude-memory
cp src/*.py ~/.claude-memory/
cp scripts/*.sh ~/.claude-memory/
chmod +x ~/.claude-memory/*.sh ~/.claude-memory/*.py

# Create command wrappers
mkdir -p ~/.local/bin
echo '#!/bin/bash
python3 ~/.claude-memory/gemini_orchestrator.py "$@"' > ~/.local/bin/orchestrate
echo '#!/bin/bash
python3 ~/.claude-memory/memory_interface.py "$@"' > ~/.local/bin/memory
echo '#!/bin/bash
python3 ~/.claude-memory/project_wizard.py "$@"' > ~/.local/bin/project-wizard
echo '#!/bin/bash
~/.claude-memory/claude_start.sh "$@"' > ~/.local/bin/claude-start
chmod +x ~/.local/bin/{orchestrate,memory,project-wizard,claude-start}

# Ensure ~/.local/bin is in PATH
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc
source ~/.bashrc
```

### Step 3: Install the Provider Wrappers

The orchestrator talks to AI providers through small Node programs in
`~/.claude/commands`, named after the provider they serve (`gemini-cli`,
`qwen-cli`, `kimi-cli`). The repository ships a ready-made wrapper:

```bash
python3 provider-clis/install.py
```

Then set up the provider CLI itself:

1. **Gemini** (primary) - install the Gemini CLI and run `gemini auth login`.
   A free account is enough; `GEMINI_TIER` selects which limits the tool assumes.
2. **Qwen** (fallback) - get an API key from [DashScope](https://dashscope.console.aliyun.com/)
3. **Kimi** (emergency fallback) - get an API key from [Moonshot](https://platform.moonshot.cn/)
   and `export MOONSHOT_API_KEY=sk-...`

The wrapper contract is documented in [docs/provider-cli.md](docs/provider-cli.md).
Check the setup at any time with `orchestrate doctor`.

> The orchestrator commands (`init`, `analyze`, `replan`, `stuck`, `summary`)
> always use the **Gemini** wrapper. The automatic fallback to Qwen and Kimi
> applies to the memory consolidator.

## Quick Start

> ⚠️ **IMPORTANT:** Run these commands in a **regular terminal**, NOT inside Claude Code!

### All in ONE Terminal - Simple!

```bash
cd /your/project
orchestrate doctor                              # optional: check the setup
orchestrate init "Your task description here"
orchestrate watch &
ralph --monitor
```

**That's it!** 🚀

`orchestrate doctor` is optional, but it reports a missing provider wrapper
before the first command fails instead of after.

### What Each Command Does

| Command | New Terminal? | What Happens |
|---------|---------------|--------------|
| `orchestrate init "..."` | No | Gemini creates PROMPT.md + @fix_plan.md |
| `orchestrate template` | No | Shows the plan format the model is asked to produce |
| `orchestrate selftest` | No | Runs the whole loop offline against the bundled provider stand-in |
| `orchestrate watch &` | No | Runs in background (`&`), monitors for stalls |
| `ralph --monitor` | No | Opens tmux, starts Claude in controlled loop |

### Example with Real Task

```bash
cd ~/projects/my-api
orchestrate doctor
orchestrate init "Create a REST API for a booking system with Flask, JWT auth, and SQLite"
orchestrate watch &
ralph --monitor
```

### During Development (Optional)

```bash
# Add new task to current session
orchestrate add "Also add user profile editing"

# If stuck on something (in another terminal)
orchestrate stuck "Getting connection timeout errors"

# Check progress
orchestrate analyze

# End session
orchestrate summary
orchestrate watch --stop
```

### Why NOT Inside Claude Code?

```
❌ WRONG: Running inside Claude
   → Claude sees files immediately
   → Starts working without Ralph loop
   → No Watch daemon monitoring
   → Loses orchestration benefits

✅ CORRECT: Running in terminal
   → Gemini plans strategically
   → Ralph controls Claude
   → Watch daemon monitors
   → Memory persists across sessions
```

## Components

### 1. Gemini Orchestrator (`src/gemini_orchestrator.py`)

The strategic brain that:
- Analyzes user tasks and creates execution plans
- Generates `PROMPT.md` (instructions) and `@fix_plan.md` (task list)
- Provides help when stuck
- Summarizes sessions for context preservation

**Commands:**
```bash
orchestrate init "task description"  # Initialize new task
orchestrate add "additional task"    # Add task to running session
orchestrate analyze                   # Analyze current situation
orchestrate replan                    # Re-prioritize tasks
orchestrate stuck "error description" # Get help with blockers
orchestrate summary                   # Generate session summary
orchestrate next                      # Suggest next action
orchestrate watch                     # Start watch daemon (monitors Ralph)
orchestrate watch --status            # Show watch daemon status
orchestrate watch --stop              # Stop watch daemon
orchestrate hint                      # Read current orchestrator hint
orchestrate doctor                    # Check the installation
```

#### Watch Daemon (NEW!)

The watch daemon automatically monitors Ralph and intervenes when stuck:

```
┌─────────────────────────────────────────────────────────┐
│  Terminal 1: orchestrate watch                          │
│     ├──▶ Monitors @fix_plan.md every 60s               │
│     ├──▶ Detects stalls (>180s without change)         │
│     ├──▶ Writes hints → .orchestrator_hints.md         │
│     └──▶ Escalates after 3 consecutive stalls          │
│                                                         │
│  Terminal 2: ralph --monitor                            │
│     ├──▶ Reads PROMPT.md + @fix_plan.md                │
│     ├──▶ Checks .orchestrator_hints.md for guidance    │
│     └──▶ Marks [x] → Watch detects progress            │
└─────────────────────────────────────────────────────────┘
```

**Communication Files:**
| File | Purpose |
|------|---------|
| `.orchestrator_hints.md` | Hints from watch daemon |
| `status.json` | Ralph status (written by Ralph) |

### 2. Multi-Provider Consolidator (`src/multi_provider_consolidator.py`)

Handles memory consolidation with automatic provider fallback:

| Provider | Priority | Model | Daily Limit (own) | Context |
|----------|----------|-------|-------------|---------|
| Gemini | 1 | `gemini-2.0-flash` | ~10,000 | 1M tokens |
| Qwen | 2 | `qwen3-turbo` | ~500 | 32K tokens |
| Kimi | 3 | `kimi-k2-0711` | ~100 | 256K tokens |

With `GEMINI_TIER=free` the Gemini entry switches to `gemini-3.0-flash`,
~60 calls/day and 1M tokens of context.

**Commands:**
```bash
python3 ~/.claude-memory/multi_provider_consolidator.py status  # Show status
python3 ~/.claude-memory/multi_provider_consolidator.py force   # Force consolidation
python3 ~/.claude-memory/multi_provider_consolidator.py daemon  # Run as daemon
```

### 3. Memory Interface (`src/memory_interface.py`)

Simple key-value and event storage:

```bash
memory write "key" "value"           # Store knowledge
memory read "key"                    # Retrieve knowledge
memory event '{"action": "done"}'    # Log event
memory context 4000                  # Get context for prompts
memory status                        # Show memory status
```

### 4. Ralph System (`ralph-system/`)

Autonomous development loop based on [ralph-claude-code](https://github.com/frankbria/ralph-claude-code):

- **Circuit Breaker**: Prevents infinite loops
- **Exit Detection**: Stops when tasks are complete
- **Rate Limiting**: Respects API limits
- **tmux Integration**: Live monitoring dashboard

## Usage Guide

### Starting a New Project

```bash
# Create project directory
mkdir my-project && cd my-project

# Start orchestration system
claude-start

# Let Gemini plan the project
orchestrate init "Build a user authentication system with JWT tokens"

# Review generated files
cat PROMPT.md       # Instructions for Claude
cat @fix_plan.md    # Prioritized task list

# Start autonomous development
ralph --monitor
```

### Handling Problems

When Claude gets stuck:

```bash
# Get strategic help from Gemini
orchestrate stuck "TypeError: Cannot read property 'id' of undefined in UserController"

# Gemini will:
# 1. Analyze the error in context of all previous events
# 2. Check what was attempted before
# 3. Suggest alternative approaches
# 4. Optionally update the task plan
```

### Session Management

```bash
# At the end of a work session
orchestrate summary

# This creates a summary that includes:
# - What was accomplished
# - Key decisions made
# - Open items
# - Recommendations for next session

# The summary is saved and will be available next time you run:
claude-start
```

## Configuration

### Environment Variables

```bash
# Provider tier (affects rate limits)
export GEMINI_TIER="pro"  # or "free"

# Memory directory (default: ~/.claude-memory)
export ORCHESTRATOR_MEMORY_DIR="$HOME/.claude-memory"

# Directory with the provider CLI wrappers (default: ~/.claude/commands).
# Must contain the files gemini-cli, qwen-cli and/or kimi-cli.
# See docs/provider-cli.md for the contract.
export ORCHESTRATOR_CLI_DIR="$HOME/.claude/commands"

# Node binary used to run the provider CLIs (default: node)
export ORCHESTRATOR_NODE_BIN="node"

# Watch daemon tuning (seconds; iteration cap 0 = run forever)
export ORCHESTRATOR_WATCH_INTERVAL="60"
export ORCHESTRATOR_STALL_THRESHOLD="180"
export ORCHESTRATOR_MAX_WATCH_ITERATIONS="0"
```

### Customizing Providers

Edit `src/multi_provider_consolidator.py`:

```python
PROVIDERS = {
    "gemini": {
        "cli_name": "gemini-cli",       # file name inside ORCHESTRATOR_CLI_DIR
        "model": "gemini-2.0-flash",    # or other models
        "context": 2_000_000,
        "daily_limit": 10000,           # adjust based on subscription
        "cooldown_hours": 0.1,
        "priority": 1,
        "payload": {"yolo": True},
    },
    # ... other providers
}
```

Every entry needs all of these keys - a missing one raises a `KeyError` during
consolidation. The fallback order is fixed in the code.

## Testing & Quality

The repository ships a **fully offline, deterministic** test suite: provider
CLIs and subprocess calls are mocked, all state lives in temporary directories.

```bash
pip install -r requirements-dev.txt

python -m compileall -q src/     # syntax check
python -m ruff check src/ tests/ # lint
python -m pytest                 # unit + security + regression tests
```

Covered by the suite:

- secret redaction, atomic writes, size limits, symlink guards
- malformed JSON / JSONL and unreadable state files (no crashes)
- PID-file handling (refuses `pid <= 1`, foreign processes, own PID)
- bounded CLI output, timeouts, provider cooldown/daily limits
- command injection / path traversal guards in the shell scripts
- `orchestrate add` including backup and duplicate detection
- the provider CLI contract (request shape, one-line JSON answer, exit codes)

`pip-audit` is optional: the runtime has **no third-party Python dependencies**
(`requirements.txt` is intentionally empty), so only dev tools would be audited.

### Offline proof and product audit

```bash
bash scripts/run_proof.sh   # 31 criteria of the documented user journey
```

The proof runner walks the documented journey end to end in a throwaway home
directory and prints one PASS/FAIL line per criterion. It needs no network, no
LLM and no subscription.

[docs/visual-proof.md](docs/visual-proof.md) records the rendered-output audit
of 2026-12-04: what was measured, which gate verdicts two independent
reviewers gave, what was fixed, and which findings are still open.

---

# Deutsche Dokumentation

## Übersicht

Dieses System löst ein fundamentales Problem bei KI-unterstützter Entwicklung: **Kontextverlust**.

Traditionelle KI-Assistenten vergessen alles zwischen Sessions. Claude Code, obwohl leistungsstark, hat ein begrenztes Kontextfenster (~200K Token), das bei komplexen Projekten erschöpft wird.

**Unsere Lösung:** Nutze Geminis 1M Token Kontext als "strategisches Gehirn", das:
- Sich an alles über Sessions hinweg erinnert
- Aufgaben strategisch plant und priorisiert
- Muster erkennt und Strategie anpasst
- Ausführung an Claude delegiert (den besten Coder)

### Kern-Innovation

```
┌─────────────────────────────────────────────────────────────────┐
│  GEMINI (1M KONTEXT) = Strategisches Gehirn                   │
│  • Hält das volle Kontextfenster des Providers bereit         │
│  • Generiert PROMPT.md + @fix_plan.md                          │
│  • Priorisiert Aufgaben, erkennt Muster                        │
│  • Passt Strategie bei Problemen an                            │
└──────────────────────────┬──────────────────────────────────────┘
                           ↓
┌─────────────────────────────────────────────────────────────────┐
│  RALPH LOOP = Autonome Ausführung                              │
│  • Liest PROMPT.md, arbeitet @fix_plan.md ab                   │
│  • Circuit-Breaker, Exit-Detection                             │
│  • Verhindert Endlosschleifen und API-Verschwendung            │
└──────────────────────────┬──────────────────────────────────────┘
                           ↓
┌─────────────────────────────────────────────────────────────────┐
│  CLAUDE = Executor                                              │
│  • Schreibt Code, nutzt Tools                                  │
│  • Loggt Events → zurück zu Gemini                             │
│  • Beste Code-Generierung seiner Klasse                        │
└─────────────────────────────────────────────────────────────────┘
```

## Architektur

### Warum das funktioniert

| Aspekt | Ohne Orchestrator | Mit Gemini Orchestrator |
|--------|-------------------|-------------------------|
| **Kontext** | Claude vergisst nach ~200K | Gemini behält 1M Token |
| **Planung** | Claude improvisiert | Gemini plant strategisch |
| **Muster** | Werden nicht erkannt | Gemini erkennt Wiederholungen |
| **Anpassung** | Manuelle Intervention nötig | Automatische Neupriorisierung |
| **Fehler** | Claude stuck → User muss helfen | Gemini schlägt Alternativen vor |

### Komponenten-Interaktion

```
User gibt Aufgabe
       ↓
orchestrate init "Baue REST API"
       ↓
Gemini analysiert & generiert PROMPT.md + @fix_plan.md
       ↓
ralph --monitor (autonome Schleife)
       ↓
Claude führt Tasks aus, loggt Events
       ↓
Events → ~/.claude-memory/events.jsonl
       ↓
Consolidator merged Events alle 5 min (Pro-Tier) / 15 min (Free-Tier),
solange sein Daemon läuft
       ↓
Bei Problemen: orchestrate stuck "Beschreibung"
       ↓
Nach vielen Tasks: orchestrate analyze
       ↓
Session Ende: orchestrate summary
```

## Installation

### Voraussetzungen

- Python 3.8+
- Bash 4.0+
- Node.js (führt die Provider-CLI-Wrapper aus)
- Claude Code CLI (`claude` im PATH; Ralph führt es für jede Aufgabe aus)
- tmux (nur für `ralph --monitor` nötig)
- jq (optional - nur das Monitor-Dashboard liest es, sonst greifen Defaults)

### Schritt 1: Repository klonen

```bash
git clone https://github.com/Ralle1976/selbst-orchestrierend.git
cd selbst-orchestrierend
```

### Schritt 2: Komponenten installieren

```bash
# Python-Abhängigkeiten installieren
pip install --user -r requirements.txt

# Ralph global installieren
cd ralph-system
./install.sh
cd ..

# Kerndateien ins Claude-Memory-Verzeichnis kopieren
mkdir -p ~/.claude-memory
cp src/*.py ~/.claude-memory/
cp scripts/*.sh ~/.claude-memory/
chmod +x ~/.claude-memory/*.sh ~/.claude-memory/*.py

# Befehlswrapper erstellen
mkdir -p ~/.local/bin
echo '#!/bin/bash
python3 ~/.claude-memory/gemini_orchestrator.py "$@"' > ~/.local/bin/orchestrate
echo '#!/bin/bash
python3 ~/.claude-memory/memory_interface.py "$@"' > ~/.local/bin/memory
echo '#!/bin/bash
python3 ~/.claude-memory/project_wizard.py "$@"' > ~/.local/bin/project-wizard
echo '#!/bin/bash
~/.claude-memory/claude_start.sh "$@"' > ~/.local/bin/claude-start
chmod +x ~/.local/bin/{orchestrate,memory,project-wizard,claude-start}

# Sicherstellen dass ~/.local/bin im PATH ist
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc
source ~/.bashrc
```

### Schritt 3: Provider-Wrapper installieren

Der Orchestrator spricht die KI-Provider über kleine Node-Programme in
`~/.claude/commands` an, benannt nach dem jeweiligen Provider (`gemini-cli`,
`qwen-cli`, `kimi-cli`). Das Repository liefert einen fertigen Wrapper:

```bash
python3 provider-clis/install.py
```

Danach die Provider-CLI selbst einrichten:

1. **Gemini** (Primär) - Gemini CLI installieren und `gemini auth login` ausführen.
   Ein kostenloses Konto genügt; `GEMINI_TIER` legt fest, welche Limits das Tool annimmt.
2. **Qwen** (Fallback) - API-Key von [DashScope](https://dashscope.console.aliyun.com/) holen
3. **Kimi** (Notfall-Fallback) - API-Key von [Moonshot](https://platform.moonshot.cn/) holen
   und `export MOONSHOT_API_KEY=sk-...`

Der Wrapper-Vertrag steht in [docs/provider-cli.md](docs/provider-cli.md).
Die Einrichtung lässt sich jederzeit mit `orchestrate doctor` prüfen.

> Die Orchestrator-Befehle (`init`, `analyze`, `replan`, `stuck`, `summary`)
> nutzen immer den **Gemini**-Wrapper. Das automatische Fallback auf Qwen und
> Kimi gilt für den Memory-Consolidator.

## Schnellstart

> ⚠️ **WICHTIG:** Diese Befehle im **normalen Terminal** ausführen, NICHT in Claude Code!

### Alles in EINEM Terminal - Einfach!

```bash
cd /dein/projekt
orchestrate doctor                              # optional: Setup prüfen
orchestrate init "Deine Aufgabenbeschreibung hier"
orchestrate watch &
ralph --monitor
```

**Das war's!** 🚀

`orchestrate doctor` ist optional, meldet einen fehlenden Provider-Wrapper
aber vor dem ersten fehlschlagenden Befehl statt danach.

### Was jeder Befehl macht

| Befehl | Neues Terminal? | Was passiert |
|--------|-----------------|--------------|
| `orchestrate init "..."` | Nein | Gemini erstellt PROMPT.md + @fix_plan.md |
| `orchestrate template` | Nein | Zeigt das Plan-Format, das das Modell erzeugen soll |
| `orchestrate selftest` | Nein | Führt den ganzen Ablauf offline gegen den mitgelieferten Provider-Stand-in aus |
| `orchestrate watch &` | Nein | Läuft im Hintergrund (`&`), überwacht auf Stillstand |
| `ralph --monitor` | Nein | Öffnet tmux, startet Claude kontrolliert |

### Beispiel mit echter Aufgabe

```bash
cd ~/projekte/meine-api
orchestrate init "Erstelle REST API für Buchungssystem mit Flask, JWT Auth und SQLite"
orchestrate watch &
ralph --monitor
```

### Während der Entwicklung (Optional)

```bash
# Neue Aufgabe zur laufenden Session hinzufügen
orchestrate add "Auch Benutzerprofil-Bearbeitung hinzufügen"

# Bei Blockern (in anderem Terminal)
orchestrate stuck "Bekomme Connection Timeout Fehler"

# Fortschritt prüfen
orchestrate analyze

# Session beenden
orchestrate summary
orchestrate watch --stop
```

### Warum NICHT in Claude Code?

```
❌ FALSCH: Ausführung in Claude
   → Claude sieht Dateien sofort
   → Arbeitet ohne Ralph-Loop
   → Kein Watch-Daemon Überwachung
   → Verliert Orchestrierungs-Vorteile

✅ RICHTIG: Ausführung im Terminal
   → Gemini plant strategisch
   → Ralph kontrolliert Claude
   → Watch-Daemon überwacht
   → Gedächtnis bleibt zwischen Sessions
```

## Komponenten

### 1. Gemini Orchestrator (`src/gemini_orchestrator.py`)

Das strategische Gehirn, das:
- User-Aufgaben analysiert und Ausführungspläne erstellt
- `PROMPT.md` (Anweisungen) und `@fix_plan.md` (Aufgabenliste) generiert
- Hilfe bei Blockern bietet
- Sessions für Kontexterhaltung zusammenfasst

**Befehle:**
```bash
orchestrate init "Aufgabenbeschreibung"  # Neue Aufgabe initialisieren
orchestrate add "Zusätzliche Aufgabe"    # Task zu laufender Session hinzufügen
orchestrate analyze                       # Aktuelle Situation analysieren
orchestrate replan                        # Aufgaben neu priorisieren
orchestrate stuck "Fehlerbeschreibung"    # Hilfe bei Blockern
orchestrate summary                       # Session-Zusammenfassung erstellen
orchestrate next                          # Nächste Aktion vorschlagen
orchestrate watch                         # Watch-Daemon starten
orchestrate watch --status                # Watch-Daemon Status anzeigen
orchestrate watch --stop                  # Watch-Daemon stoppen
orchestrate hint                          # Aktuellen Hint lesen
orchestrate doctor                        # Installation prüfen
```

### 2. Multi-Provider Consolidator (`src/multi_provider_consolidator.py`)

Handhabt Memory-Konsolidierung mit automatischem Provider-Fallback:

| Provider | Priorität | Modell | Tageslimit (eigenes) | Kontext |
|----------|-----------|--------|------------|---------|
| Gemini | 1 | `gemini-2.0-flash` | ~10.000 | 1M Token |
| Qwen | 2 | `qwen3-turbo` | ~500 | 32K Token |
| Kimi | 3 | `kimi-k2-0711` | ~100 | 256K Token |

Mit `GEMINI_TIER=free` wechselt Gemini auf `gemini-3.0-flash`,
~60 Aufrufe/Tag und 1M Token Kontext.

**Befehle:**
```bash
python3 ~/.claude-memory/multi_provider_consolidator.py status  # Status zeigen
python3 ~/.claude-memory/multi_provider_consolidator.py force   # Konsolidierung erzwingen
python3 ~/.claude-memory/multi_provider_consolidator.py daemon  # Als Daemon starten
```

### 3. Memory Interface (`src/memory_interface.py`)

Einfacher Key-Value und Event-Speicher:

```bash
memory write "key" "value"           # Wissen speichern
memory read "key"                    # Wissen abrufen
memory event '{"action": "done"}'    # Event loggen
memory context 4000                  # Kontext für Prompts holen
memory status                        # Memory-Status zeigen
```

### 4. Ralph System (`ralph-system/`)

Autonome Entwicklungsschleife basierend auf [ralph-claude-code](https://github.com/frankbria/ralph-claude-code):

- **Circuit Breaker**: Verhindert Endlosschleifen
- **Exit Detection**: Stoppt wenn Aufgaben erledigt
- **Rate Limiting**: Respektiert API-Limits
- **tmux Integration**: Live-Monitoring-Dashboard

## Nutzungsanleitung

### Neues Projekt starten

```bash
# Projektverzeichnis erstellen
mkdir mein-projekt && cd mein-projekt

# Orchestrierungssystem starten
claude-start

# Gemini das Projekt planen lassen
orchestrate init "Baue ein Benutzer-Authentifizierungssystem mit JWT Tokens"

# Generierte Dateien prüfen
cat PROMPT.md       # Anweisungen für Claude
cat @fix_plan.md    # Priorisierte Aufgabenliste

# Autonome Entwicklung starten
ralph --monitor
```

### Probleme behandeln

Wenn Claude feststeckt:

```bash
# Strategische Hilfe von Gemini holen
orchestrate stuck "TypeError: Cannot read property 'id' of undefined in UserController"

# Gemini wird:
# 1. Den Fehler im Kontext aller vorherigen Events analysieren
# 2. Prüfen was zuvor versucht wurde
# 3. Alternative Ansätze vorschlagen
# 4. Optional den Aufgabenplan aktualisieren
```

### Session-Verwaltung

```bash
# Am Ende einer Arbeitssession
orchestrate summary

# Dies erstellt eine Zusammenfassung die enthält:
# - Was erreicht wurde
# - Getroffene Entscheidungen
# - Offene Punkte
# - Empfehlungen für nächste Session

# Die Zusammenfassung wird gespeichert und ist beim nächsten Start verfügbar:
claude-start
```

## Konfiguration

### Umgebungsvariablen

```bash
# Provider-Tier (beeinflusst Rate-Limits)
export GEMINI_TIER="pro"  # oder "free"

# Memory-Verzeichnis (Standard: ~/.claude-memory)
export ORCHESTRATOR_MEMORY_DIR="$HOME/.claude-memory"
```

### Provider anpassen

`src/multi_provider_consolidator.py` bearbeiten:

```python
PROVIDERS = {
    "gemini": {
        "cli_name": "gemini-cli",       # Dateiname in ORCHESTRATOR_CLI_DIR
        "model": "gemini-2.0-flash",    # oder andere Modelle
        "context": 2_000_000,
        "daily_limit": 10000,           # je nach Abo anpassen
        "cooldown_hours": 0.1,
        "priority": 1,
        "payload": {"yolo": True},
    },
    # ... andere Provider
}
```

Jeder Eintrag braucht alle diese Schlüssel - ein fehlender führt während der
Konsolidierung zu einem `KeyError`. Die Fallback-Reihenfolge steht fest im Code.

### Umgebungsvariablen (vollständig)

```bash
export ORCHESTRATOR_MEMORY_DIR="$HOME/.claude-memory"   # State-Verzeichnis
export ORCHESTRATOR_CLI_DIR="$HOME/.claude/commands"     # Provider-CLI-Wrapper
export ORCHESTRATOR_NODE_BIN="node"                      # Node-Binary
export ORCHESTRATOR_WATCH_INTERVAL="60"                  # Watch-Poll (Sekunden)
export ORCHESTRATOR_STALL_THRESHOLD="180"                # Stillstand (Sekunden)
export ORCHESTRATOR_MAX_WATCH_ITERATIONS="0"             # 0 = endlos
```

## Tests & Qualität

Die Testsuite läuft **komplett offline und deterministisch** (Provider-CLIs und
Subprozesse gemockt, alle Zustände in temporären Verzeichnissen):

```bash
pip install -r requirements-dev.txt

python -m compileall -q src/
python -m ruff check src/ tests/
python -m pytest
```

Abgedeckt: Secret-Redaction, atomare Writes, Größenlimits, Symlink-Schutz,
korrupte JSON/JSONL-Dateien, PID-Datei-Härtung, Timeouts/Output-Limits,
Command-Injection- und Path-Traversal-Schutz der Shell-Skripte sowie
`orchestrate add` (Backup + Duplikat-Erkennung).

Hinweis: `requirements.txt` ist bewusst leer (nur Standardbibliothek), daher
prüft `pip-audit` nur die Dev-Werkzeuge.

---

## License / Lizenz

MIT License - see [LICENSE](LICENSE) for details.

## Credits / Danksagungen

- [Ralph for Claude Code](https://github.com/frankbria/ralph-claude-code) by Frank Bria
- Anthropic for Claude
- Google for Gemini
- Alibaba for Qwen
- Moonshot for Kimi

## Author / Autor

**Ralle1976** - [GitHub](https://github.com/Ralle1976)

---

*Built with AI, orchestrated by AI, for humans who want to get things done.*

*Gebaut mit KI, orchestriert von KI, für Menschen die Dinge erledigen wollen.*

---

## Project Wizard / Projekt-Wizard

### Interactive Project Setup / Interaktives Projekt-Setup

The Project Wizard helps you define your project through targeted questions and generates optimized configuration files.

Der Projekt-Wizard hilft dir, dein Projekt durch gezielte Fragen zu definieren und generiert optimierte Konfigurationsdateien.

### Usage / Nutzung

```bash
# Interactive mode (recommended)
project-wizard interactive

# Quick setup from description
project-wizard quick "Build a REST API for user management"

# Show available templates
project-wizard templates
```

### What the Wizard Does / Was der Wizard macht

1. **Asks targeted questions** about project type, technologies, features
2. **Suggests technologies** based on your choices
3. **Recommends agents/skills** for your project type
4. **Generates optimized** PROMPT.md and @fix_plan.md

### Available Templates / Verfügbare Templates

| Template | Description |
|----------|-------------|
| Web Fullstack | Frontend + Backend + Database |
| REST API | Backend-only API service |
| CLI Tool | Command-line application |
| Automation | Workflow automation scripts |

### Example Session / Beispiel-Session

```
$ project-wizard interactive

╔═══════════════════════════════════════════════════════════╗
║         🧙 Project Wizard - Projekt-Initialisierung       ║
╚═══════════════════════════════════════════════════════════╝

? What kind of project? → REST API
? Preferred language?   → Python
? Features needed?      → Auth, Database, Tests
? Scope?                → MVP

✅ Files created:
   • PROMPT.md
   • @fix_plan.md

Recommended agents: api-architect, security-reviewer
Next step: ralph --monitor
```

