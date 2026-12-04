"""Tests for orchestrator use cases with a mocked LLM client (fully offline)."""

import json

import pytest

import orchestrator_config as config
import orchestrator_io as io_utils
import orchestrator_service as service
import orchestrator_session as session

INIT_RESPONSE = """---PROMPT_MD_START---
# Demo

## Ziel
Etwas bauen
---PROMPT_MD_END---

---FIX_PLAN_START---
# Task-Liste

## Phase 1: Start
- [ ] Erster Task
---FIX_PLAN_END---
"""


@pytest.fixture
def llm_reply(monkeypatch):
    """Route LLM calls to a canned answer and record the prompts."""

    def _install(reply):
        calls = []

        def fake_call(prompt, model="gemini-2.0-flash", **_kwargs):
            calls.append(prompt)
            return reply

        monkeypatch.setattr(service.llm, "call_llm", fake_call)
        return calls

    return _install


def test_init_writes_both_files(work, llm_reply):
    llm_reply(INIT_RESPONSE)
    assert service.init_task("Baue etwas") == 0
    assert "## Ziel" in (work / "PROMPT.md").read_text(encoding="utf-8")
    plan = (work / "@fix_plan.md").read_text(encoding="utf-8")
    assert "- [ ] Erster Task" in plan


def test_init_returns_failure_when_llm_fails(work, llm_reply):
    llm_reply(None)
    assert service.init_task("Baue etwas") == 1
    assert not (work / "PROMPT.md").exists()


def test_init_ignores_response_without_markers(work, llm_reply):
    llm_reply("Ich habe keine Ahnung, hier ist Prosa.")
    assert service.init_task("Baue etwas") == 1
    assert not (work / "PROMPT.md").exists()
    assert not (work / "@fix_plan.md").exists()


def test_init_rejects_reversed_markers(work, llm_reply):
    llm_reply("---PROMPT_MD_END--- inhalt ---PROMPT_MD_START---")
    assert service.init_task("x") == 1
    assert not (work / "PROMPT.md").exists()


def test_init_rejects_oversized_prompt_section(work, llm_reply, monkeypatch):
    monkeypatch.setattr(config, "MAX_PROMPT_BYTES", 10)
    llm_reply(INIT_RESPONSE)
    assert service.init_task("x") in (0, 1)
    assert not (work / "PROMPT.md").exists()


def test_init_logs_decision_without_secrets(work, memory, llm_reply):
    token = "sk-" + "aAbBcCdDeEfFgGhHiIjJkKlLmMnNoOpPqQ"
    llm_reply(INIT_RESPONSE)
    service.init_task(f"Baue etwas mit {token}")
    log = (memory / "orchestrator_decisions.jsonl").read_text(encoding="utf-8")
    assert token not in log
    assert "[REDACTED]" in log


def test_add_task_writes_plan_and_backup(work):
    plan = work / "@fix_plan.md"
    plan.write_text("# Task-Liste\n\n## Phase 1\n- [x] Alt\n- [ ] Offen\n", encoding="utf-8")
    assert session.add_task("Neue Aufgabe") == 0
    updated = plan.read_text(encoding="utf-8")
    assert "- [ ] Neue Aufgabe (Prioritaet: NEU)" in updated
    assert "- [x] Alt" in updated
    backup = work / "@fix_plan.md.bak"
    assert backup.exists()
    assert "- [ ] Neue Aufgabe" not in backup.read_text(encoding="utf-8")


def test_add_task_creates_plan_when_missing(work):
    assert session.add_task("Erste Aufgabe") == 0
    assert "- [ ] Erste Aufgabe (Prioritaet: NEU)" in (work / "@fix_plan.md").read_text(encoding="utf-8")


def test_add_task_rejects_empty_input(work):
    assert session.add_task("   ") == 1
    assert not (work / "@fix_plan.md").exists()


def test_add_task_rejects_duplicates(work):
    plan = work / "@fix_plan.md"
    plan.write_text("# Task-Liste\n\n## Phase 1\n- [ ] Doppelt\n", encoding="utf-8")
    assert session.add_task("Doppelt") == 1
    assert plan.read_text(encoding="utf-8").count("Doppelt") == 1


def test_add_task_emits_event(work, memory):
    session.add_task("Etwas")
    events = io_utils.load_jsonl_tail(memory / "events.jsonl", 10)
    assert events[-1]["action"] == "orchestrate_add"
    assert events[-1]["task"] == "Etwas"


def test_add_task_redacts_secrets(work, memory):
    """A credential in a task must not reach the plan file or the event log.

    @fix_plan.md is embedded verbatim into the LLM prompt, so an unredacted
    task would send the secret to the provider.
    """
    secret = "sk-" + "a" * 24
    assert session.add_task(f"Nutze Key {secret} hier") == 0
    plan = (work / "@fix_plan.md").read_text(encoding="utf-8")
    assert secret not in plan
    assert "REDACTED" in plan
    events = (memory / "events.jsonl").read_text(encoding="utf-8")
    assert secret not in events


def test_replan_rejects_non_plan_output(work, llm_reply):
    plan = work / "@fix_plan.md"
    plan.write_text("# Task-Liste\n- [ ] Original\n", encoding="utf-8")
    llm_reply("Ich kann das leider nicht.")
    assert service.replan() == 1
    assert "Original" in plan.read_text(encoding="utf-8")


def test_replan_accepts_valid_plan(work, llm_reply):
    llm_reply("# Task-Liste\n\n## Phase 1\n- [ ] Neu\n")
    assert service.replan() == 0
    assert "- [ ] Neu" in (work / "@fix_plan.md").read_text(encoding="utf-8")


def test_analyze_reports_counts(work, llm_reply, capsys):
    (work / "@fix_plan.md").write_text("# Plan\n- [x] A\n- [ ] B\n", encoding="utf-8")
    prompts = llm_reply("Analyse-Text")
    assert service.analyze_situation() == 0
    assert "Erledigt: 1" in prompts[0]
    assert "Offen: 1" in prompts[0]
    assert "Analyse-Text" in capsys.readouterr().out


def test_summary_persists_and_caps_history(work, memory, llm_reply):
    io_utils.save_json(memory / "summaries.json", {"session_summaries": [{"summary": f"s{i}"} for i in range(25)]})
    llm_reply("Zusammenfassung")
    assert service.generate_summary() == 0
    data = io_utils.load_json(memory / "summaries.json", {})
    assert len(data["session_summaries"]) == 20
    assert data["session_summaries"][-1]["summary"] == "Zusammenfassung"


def test_summary_survives_corrupt_summaries_file(work, memory, llm_reply):
    (memory / "summaries.json").write_text("{broken", encoding="utf-8")
    llm_reply("Neu")
    assert service.generate_summary() == 0
    assert io_utils.load_json(memory / "summaries.json", {})["session_summaries"][0]["summary"] == "Neu"


@pytest.mark.parametrize(
    "plan,expected",
    [
        ("# P\n- [x] A\n", "Alle Tasks erledigt"),
        ("", "Keine Tasks gefunden"),
        ("# P\n- [ ] A\n", "Naechster Schritt"),
    ],
)
def test_suggest_next_states(work, capsys, plan, expected):
    (work / "@fix_plan.md").write_text(plan, encoding="utf-8")
    assert session.suggest_next() == 0
    assert expected in capsys.readouterr().out


def test_suggest_next_warns_about_errors(work, memory, capsys):
    (work / "@fix_plan.md").write_text("# P\n- [ ] A\n", encoding="utf-8")
    io_utils.append_jsonl(memory / "events.jsonl", [{"action": "error happened"}] * 3)
    session.suggest_next()
    assert "Fehler in den letzten 10 Events" in capsys.readouterr().out


def test_events_with_malformed_lines_are_skipped(memory):
    (memory / "events.jsonl").write_text('{"action":"ok"}\ngarbage\n', encoding="utf-8")
    events = service.load_events(10)
    assert events == [{"action": "ok"}]


def test_is_running_inside_claude(monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_SESSION", "abc")
    assert service.is_running_inside_claude() is True
    monkeypatch.delenv("CLAUDE_CODE_SESSION")
    monkeypatch.setenv("_", "/usr/bin/orchestrate")
    assert service.is_running_inside_claude() is False


def test_show_hint_prints_file(work, capsys):
    (work / ".orchestrator_hints.md").write_text("Hinweis", encoding="utf-8")
    assert session.show_hint() == 0
    assert "Hinweis" in capsys.readouterr().out


def test_show_hint_without_file(work, capsys):
    assert session.show_hint() == 0
    assert "Keine Hints" in capsys.readouterr().out


def test_write_state_file_rejects_symlink(work):
    outside = work.parent / "target.md"
    outside.write_text("keep", encoding="utf-8")
    link = work / "PROMPT.md"
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not permitted")
    with pytest.raises(OSError):
        service._write_state_file(link, "overwrite", 1024)
    assert outside.read_text(encoding="utf-8") == "keep"


def test_stuck_returns_failure_without_llm(work, llm_reply):
    llm_reply(None)
    assert service.handle_stuck("Fehler") == 1


def test_log_decision_never_raises_on_unwritable_log(work, monkeypatch):
    monkeypatch.setattr(service.io_utils, "append_jsonl", lambda *a, **k: (_ for _ in ()).throw(OSError("full")))
    service.log_decision("test", "in", "out")


def test_knowledge_context_is_redacted(work, memory, llm_reply):
    io_utils.save_json(
        memory / "knowledge.json",
        {"token": {"value": "sk-" + "aAbBcCdDeEfFgGhHiIjJkKlLmMnNoOpPqQ", "version": 1}},
    )
    prompts = llm_reply(INIT_RESPONSE)
    service.init_task("Aufgabe")
    assert "aAbBcCdDeEfFgGhH" not in prompts[0]
    assert json.dumps(prompts).count("[REDACTED]") >= 1


def test_state_write_uses_guard(work, monkeypatch):
    """The service must not bypass the write guard."""
    monkeypatch.setattr(service.io_utils, "is_safe_write_target", lambda _path: False)
    with pytest.raises(OSError):
        service._write_state_file(work / "PROMPT.md", "x", 1024)
    assert not (work / "PROMPT.md").exists()


def test_template_shows_the_priority_vocabulary(capsys):
    """The plan format is checkable without a model."""
    assert session.show_template() == 0
    output = capsys.readouterr().out
    for priority in ("HOCH", "MITTEL", "NIEDRIG", "NEU"):
        assert f"Prioritaet: {priority}" in output or priority in output
    assert "Task-Liste" in output


def test_selftest_runs_the_core_loop_offline(capsys):
    """The whole loop has to be checkable without a model."""
    import orchestrator_selftest as selftest

    assert selftest.run_selftest() == 0
    output = capsys.readouterr().out
    assert "ERGEBNIS: alle" in output
    assert "None" not in output
