---
name: orchestrate
description: Gemini Orchestrator - Strategische Steuerung des Multi-Agent-Systems. Nutzt Geminis 1M Kontext für Planung, Analyse und Task-Management. Automatisch aufrufen bei neuen Aufgaben, Blockern oder zur Analyse.
tools: Bash, Read, Write
---

# Gemini Orchestrator Skill

Strategisches Gehirn des Multi-Agent-Systems. Gemini hat 1M Kontext und steuert Claude.

## Wann automatisch nutzen:

1. **Neue komplexe Aufgabe** → `init`
2. **Stuck/Blocker** → `stuck`
3. **Nach 10+ Tasks** → `analyze`
4. **Session Ende** → `summary`
5. **Autonome Überwachung** → `watch`

## Commands

### Neue Aufgabe initialisieren
```bash
orchestrate init "Aufgabenbeschreibung"
```
Generiert: PROMPT.md + @fix_plan.md für Ralph

### Aufgabe zur laufenden Session hinzufügen
```bash
orchestrate add "Zusätzliche Aufgabe"
```
Hängt die Aufgabe als `- [ ] ... (Prioritaet: NEU)` an die erste Phase in @fix_plan.md an.
Läuft deterministisch (kein LLM-Call), erstellt ein Backup (`@fix_plan.md.bak`)
und loggt ein Event, damit der Watch-Daemon die Änderung erkennt.

### Watch-Daemon starten (NEU!)
```bash
orchestrate watch          # Startet Überwachungs-Daemon
orchestrate watch --status # Zeigt die PID des laufenden Daemons
orchestrate watch --stop   # Stoppt den Daemon
```
Überwacht Ralph automatisch und greift bei Stillstand ein:
- Erkennt wenn @fix_plan.md sich nicht ändert
- Schreibt Hints in `.orchestrator_hints.md`
- Eskaliert nach mehreren Stalls

### Situation analysieren
```bash
orchestrate analyze
```
Gemini analysiert Progress, Probleme, nächste Schritte

### Tasks neu priorisieren
```bash
orchestrate replan
```
Aktualisiert @fix_plan.md basierend auf aktuellem Stand

### Bei Blockern helfen
```bash
orchestrate stuck "Fehlerbeschreibung"
```
Gemini schlägt alternative Ansätze vor

### Session zusammenfassen
```bash
orchestrate summary
```
Erstellt Zusammenfassung für nächste Session

### Nächste Aktion empfehlen
```bash
orchestrate next
```

### Aktuellen Hint lesen
```bash
orchestrate hint
```

### Installation prüfen
```bash
orchestrate doctor
```
Prüft Node.js, Provider-Wrapper, Memory-Verzeichnis sowie die optionalen
Extras (Claude Code CLI, tmux, jq) und nennt für jeden Fehlstand das
Gegenmittel. Details zum Provider-Vertrag: [provider-cli.md](provider-cli.md).

### Selbsttest (offline, ohne Modell)
```bash
orchestrate selftest
```
Startet den mitgelieferten Provider-Stand-in (`provider-clis/fake-provider.js`)
genauso wie den echten Provider-CLI und prüft den kompletten Ablauf: Prompt
bauen, Marker extrahieren, Plan schreiben, Aufgaben zählen, Task einhängen,
Ereignis protokollieren. Braucht kein Konto, kein Netz und kein Modell und
schreibt nur in ein Wegwerf-Verzeichnis.

### Plan-Format anzeigen
```bash
orchestrate template
```
Zeigt das Format, in dem der Orchestrator den Task-Plan erwartet - ohne
Modell und ohne Aufruf. Die Prioritäten (`HOCH`, `MITTEL`, `NIEDRIG`, `NEU`)
sind dieselben, die `orchestrate add` in einen bestehenden Plan schreibt.

## Neuer Workflow mit Watch-Daemon

```
┌─────────────────────────────────────────────────────────┐
│  Terminal 1: orchestrate watch                          │
│     │                                                   │
│     ├──▶ Überwacht @fix_plan.md (alle 60s)             │
│     ├──▶ Erkennt Stillstand (>180s ohne Änderung)      │
│     ├──▶ Schreibt Hints → .orchestrator_hints.md       │
│     └──▶ Eskaliert nach 3x Stillstand                  │
│              │                                          │
│              ▼                                          │
│  Terminal 2: ralph --monitor                            │
│     │                                                   │
│     ├──▶ Liest PROMPT.md + @fix_plan.md                │
│     ├──▶ Prüft .orchestrator_hints.md                  │
│     ├──▶ Führt Tasks aus                               │
│     └──▶ Markiert [x] → Watch erkennt Fortschritt      │
│                                                         │
└─────────────────────────────────────────────────────────┘
```

## WICHTIG: Korrekter Workflow

**NIEMALS `orchestrate init` innerhalb von Claude Code ausführen!**

Claude sieht die generierten Dateien sofort und fängt an zu arbeiten -
ohne Ralph-Loop, ohne Watch-Daemon, ohne Kontrolle.

## Quick Start (im TERMINAL, nicht in Claude!)

```bash
# Schritt 1: Im normalen Terminal (NICHT Claude!)
cd /dein/projekt
orchestrate init "Meine Aufgabe"

# Schritt 2: Watch-Daemon starten
orchestrate watch &

# Schritt 3: Ralph starten (startet Claude kontrolliert)
ralph --monitor

# ODER alles auf einmal:
claude-start --ralph
```

**Merke:** `orchestrate init` = Terminal, `ralph --monitor` = startet Claude

## Kommunikationsdateien

| Datei | Zweck |
|-------|-------|
| `PROMPT.md` | Hauptanweisungen für Claude |
| `@fix_plan.md` | Task-Liste mit Checkboxen |
| `.orchestrator_hints.md` | Hints vom Watch-Daemon |
| `status.json` | Status von Ralph (von Ralph geschrieben) |

## Automatische Integration

Bei jeder signifikanten Aktion Event loggen:
```bash
memory event '{"action": "...", "details": "..."}'
```

## Modulaufbau (src/)

| Datei | Aufgabe |
|-------|---------|
| `gemini_orchestrator.py` | CLI-Einstieg (Argumente, Exit-Codes) |
| `orchestrator_service.py` | Use Cases mit Modell: init, analyze, replan, stuck, summary |
| `orchestrator_session.py` | Use Cases ohne Modell: add, next, hint, template |
| `orchestrator_watch.py` | Watch-Daemon, Stall-Erkennung, Interventionen |
| `orchestrator_daemon.py` | Prozess-Lebenszyklus des Watch-Daemons (PID-Datei, Stop) |
| `orchestrator_providers.py` | Provider-Registry, Provider-Status, Fallback-Kette |
| `orchestrator_ui.py` | Einheitliche Terminalausgabe (Marker, Spalten, Farbe, Fehlerblock) |
| `orchestrator_selftest.py` | Offline-Selbsttest des Kernablaufs gegen den Provider-Stand-in |
| `orchestrator_cli_client.py` | Aufruf der Provider-CLIs (Timeout, Output-Limits, Redaction) |
| `orchestrator_io.py` | Atomare Writes, tolerante JSON-Reads, Secret-Redaction |
| `orchestrator_plan.py` | Task-Listen parsen/bearbeiten (rein funktional) |
| `orchestrator_prompts.py` | Prompt-Templates |
| `orchestrator_config.py` | Pfade, Limits, Env-Overrides |
| `memory_interface.py` | Shared-Memory-CLI (Events, Knowledge, Kontext) |
| `multi_provider_consolidator.py` | Provider-Fallback für die Konsolidierung |
| `project_wizard.py` | Projekt-Setup-Generator (Templates in `orchestrator_templates.py`) |

## Sicherheit & Tests (offline)

- Alle Pfade sind über Umgebungsvariablen umleitbar
  (`ORCHESTRATOR_MEMORY_DIR`, `ORCHESTRATOR_CLI_DIR`, `ORCHESTRATOR_NODE_BIN`).
- State-Dateien werden atomar und in UTF-8 geschrieben; Symlinks als Ziel
  werden abgelehnt.
- LLM-CLI-Aufrufe haben Timeout, Output-Limits und redacten Credentials in
  Logs/Fehlern.
- Testsuite: `python -m pytest` (100 % offline, LLM/Subprozesse gemockt).
