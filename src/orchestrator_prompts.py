#!/usr/bin/env python3
"""Prompt templates for the orchestrator use cases.

Kept separate from the service layer so prompt wording can be reviewed and
tested independently of file or CLI side effects.
"""

# The plan skeleton the model is asked to produce. It lives here, not inside
# the prompt string, so the format can be shown to the user without a model
# (``orchestrate template``) and so there is exactly one definition of the
# priority vocabulary.
FIX_PLAN_TEMPLATE = """# Task-Liste

## Phase 1: [Name]
- [ ] Task 1 (Prioritaet: HOCH)
- [ ] Task 2 (Prioritaet: HOCH)

## Phase 2: [Name]
- [ ] Task 3 (Prioritaet: MITTEL)
- [ ] Task 4 (Prioritaet: MITTEL)

## Phase 3: [Name]
- [ ] Task 5 (Prioritaet: NIEDRIG)
"""

# The priorities a plan may carry. A task added during the session uses
# "NEU" so that it uses the same field as the generated tasks.
PRIORITIES = ("HOCH", "MITTEL", "NIEDRIG", "NEU")


def init_prompt(user_task: str, context_block: str) -> str:
    return f"""Du bist der strategische Orchestrator eines autonomen Entwicklungssystems.

AUFGABE VOM USER:
{user_task}

KONTEXT (bisheriges Wissen):
{context_block}

DEINE AUFGABE:
Erstelle eine vollstaendige Projektplanung fuer das Ralph-System.

WICHTIG: Integriere das bisherige Wissen in die PROMPT.md, damit Claude den Kontext hat!

AUSGABE-FORMAT (EXAKT so, mit den Markern):

---PROMPT_MD_START---
# [Projektname]

## Ziel
[Klare Beschreibung des Ziels]

## Kontext aus vorherigen Sessions
{context_block}

## Aktuelle Anforderungen
1. [Anforderung 1]
2. [Anforderung 2]
...

## Technische Vorgaben
- [Vorgabe 1]
- [Vorgabe 2]

## Exit-Kriterien
Ralph soll stoppen wenn:
- Alle Tasks in @fix_plan.md erledigt sind
- Tests erfolgreich laufen
- [Weitere Kriterien]

## Wichtige Hinweise
- [Hinweis 1]
---PROMPT_MD_END---

---FIX_PLAN_START---
{FIX_PLAN_TEMPLATE}---FIX_PLAN_END---

Sei praezise, priorisiere sinnvoll, und denke an alle notwendigen Schritte!
"""


def analyze_prompt(fix_plan: str, completed: int, pending: int, events_text: str) -> str:
    return f"""Du bist der strategische Orchestrator. Analysiere die aktuelle Situation.

AKTUELLER @fix_plan.md:
{fix_plan[:2000]}

TASK-STATUS:
- Erledigt: {completed}
- Offen: {pending}

LETZTE EVENTS:
{events_text}

ANALYSE-AUFGABEN:
1. Was wurde bisher erreicht?
2. Gibt es Probleme oder Blocker?
3. Ist die aktuelle Priorisierung noch sinnvoll?
4. Welche naechsten Schritte empfiehlst du?

Antworte strukturiert und praezise (max 300 Woerter).
"""


def replan_prompt(current_plan: str, events_text: str) -> str:
    return f"""Du bist der strategische Orchestrator. Die aktuelle Task-Liste muss ueberarbeitet werden.

AKTUELLER @fix_plan.md:
{current_plan}

LETZTE EVENTS:
{events_text}

AUFGABE:
1. Analysiere welche Tasks erledigt wurden (markiere mit [x])
2. Identifiziere neue Tasks die hinzugefuegt werden sollten
3. Re-priorisiere basierend auf Abhaengigkeiten und Wichtigkeit

AUSGABE:
Gib den KOMPLETTEN neuen @fix_plan.md aus, ready to use.
Beginne mit "# Task-Liste" und nutze das Checkbox-Format "- [ ]" bzw "- [x]".
"""


def stuck_prompt(error_description: str, current_plan: str, events_text: str) -> str:
    return f"""Du bist der strategische Orchestrator. Ein Agent ist blockiert.

PROBLEM:
{error_description}

AKTUELLER @fix_plan.md:
{current_plan[:1500]}

LETZTE EVENTS:
{events_text}

HILFE BENOETIGT:
1. Was ist die wahrscheinliche Ursache?
2. Welche alternativen Ansaetze gibt es?
3. Sollte die Task-Reihenfolge geaendert werden?
4. Gibt es fehlende Voraussetzungen?

Gib konkrete, umsetzbare Empfehlungen!
"""


def summary_prompt(completed: int, pending: int, event_count: int, events_text: str, current_plan: str) -> str:
    return f"""Du bist der strategische Orchestrator. Erstelle eine Session-Zusammenfassung.

STATISTIKEN:
- Tasks erledigt: {completed}
- Tasks offen: {pending}
- Events gesamt: {event_count}

ALLE EVENTS DIESER SESSION:
{events_text[:3000]}

AKTUELLER PLAN:
{current_plan[:1500]}

ERSTELLE:
1. **Was wurde erreicht** (Bullet Points)
2. **Wichtige Entscheidungen**
3. **Offene Punkte**
4. **Empfehlungen**

Format: Markdown, praezise, max 400 Woerter.
"""


def stall_intervention_prompt(stall_duration: int, current_plan: str, events_text: str) -> str:
    return f"""Du bist der Orchestrator. Ralph (Claude) scheint seit {stall_duration} Sekunden festzustecken.

AKTUELLER @fix_plan.md:
{current_plan[:1500]}

LETZTE EVENTS:
{events_text}

AUFGABE:
Gib einen KURZEN, KONKRETEN Hinweis (max 100 Woerter):
1. Was koennte das Problem sein?
2. Welcher konkrete naechste Schritt hilft?

Sei direkt und praktisch!
"""


def escalation_prompt(current_plan: str, events_text: str) -> str:
    return f"""Du bist der Orchestrator. Ralph (Claude) ist MEHRFACH festgesteckt. Zeit fuer eine Neuplanung.

AKTUELLER @fix_plan.md:
{current_plan}

LETZTE EVENTS:
{events_text}

ANALYSE & NEUPLANUNG:
1. Identifiziere das Kernproblem (warum steckt er fest?)
2. Welche Tasks sollten uebersprungen/vereinfacht werden?
3. Gibt es einen alternativen Ansatz?

Gib aus:
1. KURZE ANALYSE (3-5 Zeilen)
2. KONKRETER NEXT STEP (1 Zeile)
3. Optional: Neue Task-Priorisierung

Sei pragmatisch - manchmal ist 'ueberspringen' die richtige Loesung!
"""
