"""Tests for plan parsing/insertion helpers (pure functions)."""

import pytest

import orchestrator_plan as plan_utils

PLAN = """# Task-Liste

## Phase 1: Setup
- [x] Projektstruktur anlegen
- [ ] Dependencies installieren

## Phase 2: Core
- [ ] Logik implementieren
- [ ] Tests schreiben
"""


def test_count_tasks_counts_both_checkbox_states():
    assert plan_utils.count_tasks(PLAN) == (1, 3)


def test_count_tasks_ignores_non_checkbox_lines():
    assert plan_utils.count_tasks("## Heading\n- normaler Punkt\n- [ ] echt\n") == (0, 1)


def test_count_tasks_handles_empty_input():
    assert plan_utils.count_tasks("") == (0, 0)


def test_extract_between_returns_section():
    response = "noise\n---START---\n# Titel\nInhalt\n---END---\nnoise"
    assert plan_utils.extract_between(response, "---START---", "---END---", 1024) == "# Titel\nInhalt"


def test_extract_between_returns_empty_when_marker_missing():
    assert plan_utils.extract_between("nur text", "---START---", "---END---", 1024) == ""


def test_extract_between_rejects_reversed_markers():
    response = "---END--- content ---START---"
    assert plan_utils.extract_between(response, "---START---", "---END---", 1024) == ""


def test_extract_between_rejects_oversized_section():
    response = "---START---" + "x" * 5000 + "---END---"
    assert plan_utils.extract_between(response, "---START---", "---END---", 100) == ""


def test_extract_between_handles_none():
    assert plan_utils.extract_between(None, "a", "b", 10) == ""


def test_sanitize_task_text_flattens_newlines_and_brackets():
    cleaned = plan_utils.sanitize_task_text("Erste Zeile\n- [x] Injektion")
    assert "\n" not in cleaned
    assert "[" not in cleaned and "]" not in cleaned
    assert "Injektion" in cleaned


def test_sanitize_task_text_truncates():
    cleaned = plan_utils.sanitize_task_text("x" * 2000)
    assert len(cleaned) <= plan_utils.MAX_TASK_LENGTH


def test_add_task_inserts_into_first_phase():
    updated = plan_utils.add_task_to_plan(PLAN, "Neue Aufgabe")
    lines = updated.splitlines()
    inserted = lines.index("- [ ] Neue Aufgabe (Prioritaet: NEU)")
    assert lines.index("- [ ] Dependencies installieren") < inserted
    assert inserted < lines.index("## Phase 2: Core")


def test_add_task_keeps_completed_tasks_untouched():
    updated = plan_utils.add_task_to_plan(PLAN, "Neue Aufgabe")
    assert "- [x] Projektstruktur anlegen" in updated
    assert updated.count("- [x]") == PLAN.count("- [x]")


def test_add_task_rejects_duplicate():
    with pytest.raises(ValueError):
        plan_utils.add_task_to_plan(PLAN, "Dependencies installieren")


def test_add_task_rejects_empty_task():
    with pytest.raises(ValueError):
        plan_utils.add_task_to_plan(PLAN, "   ")


def test_add_task_creates_section_when_no_phases():
    updated = plan_utils.add_task_to_plan("# Task-Liste\n", "Aufgabe")
    assert "## Zusätzliche Aufgaben" in updated
    assert "- [ ] Aufgabe (Prioritaet: NEU)" in updated


def test_add_task_creates_heading_for_empty_plan():
    updated = plan_utils.add_task_to_plan("", "Aufgabe")
    assert updated.startswith("# Task-Liste")
    assert "- [ ] Aufgabe (Prioritaet: NEU)" in updated


def test_add_task_inserts_after_heading_when_phase_is_empty():
    updated = plan_utils.add_task_to_plan("# Plan\n\n## Phase 1\n\n## Phase 2\n- [ ] B\n", "A")
    assert updated.index("- [ ] A (Prioritaet: NEU)") < updated.index("## Phase 2")


def test_missing_tasks_returns_pending_descriptions():
    assert plan_utils.missing_tasks(PLAN) == [
        "Dependencies installieren",
        "Logik implementieren",
        "Tests schreiben",
    ]


@pytest.mark.parametrize(
    "response,expected",
    [
        ("# Task-Liste\n- [ ] A\n", True),
        ("# Plan\n- [x] A\n", True),
        ("Nur Prosa ohne Struktur", False),
        ("", False),
        ("# Heading ohne Checkboxen", False),
    ],
)
def test_looks_like_plan(response, expected):
    assert plan_utils.looks_like_plan(response) is expected
