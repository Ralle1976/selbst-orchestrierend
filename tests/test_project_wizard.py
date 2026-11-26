"""Tests for the project wizard generators (no interactive input needed)."""

import builtins

import pytest

import project_wizard as wizard


def test_generate_prompt_md_uses_template_defaults():
    content = wizard.generate_prompt_md({"name": "Demo", "description": "Test", "template": "rest_api"})
    assert "# Demo" in content
    assert "FastAPI" in content
    assert "MVP" in content


def test_generate_prompt_md_falls_back_for_unknown_template():
    content = wizard.generate_prompt_md({"name": "Demo", "description": "x", "template": "unbekannt"})
    assert "# Demo" in content


def test_generate_prompt_md_falls_back_for_unknown_scope():
    content = wizard.generate_prompt_md({"name": "D", "description": "x", "template": "rest_api", "scope": "riesig"})
    assert "MVP" in content


def test_generate_prompt_md_handles_missing_keys():
    content = wizard.generate_prompt_md({})
    assert "# my-project" in content


def test_generate_fix_plan_md_contains_phases():
    content = wizard.generate_fix_plan_md({"name": "Demo", "template": "cli_tool", "scope": "mvp"})
    assert "## Phase: Setup" in content
    assert "- [ ] " in content


def test_generate_fix_plan_md_production_adds_quality_tasks():
    content = wizard.generate_fix_plan_md({"name": "Demo", "template": "rest_api", "scope": "production"})
    assert "Quality Assurance" in content
    assert "Load Testing" in content


def test_generate_fix_plan_md_unknown_scope_uses_mvp():
    content = wizard.generate_fix_plan_md({"name": "Demo", "template": "rest_api", "scope": "nope"})
    assert "Quality Assurance" not in content


def test_quick_setup_writes_files(work):
    wizard.quick_setup("Baue eine API")
    assert (work / "PROMPT.md").exists()
    assert (work / "@fix_plan.md").exists()
    assert "Baue eine API" in (work / "PROMPT.md").read_text(encoding="utf-8")


def test_quick_setup_backs_up_existing_files(work):
    (work / "PROMPT.md").write_text("alt", encoding="utf-8")
    wizard.quick_setup("Neu")
    assert (work / "PROMPT.md.bak").read_text(encoding="utf-8") == "alt"


def test_quick_setup_is_utf8(work):
    wizard.quick_setup("Baue etwas mit Ümlauten und Emoji 🚀")
    text = (work / "PROMPT.md").read_text(encoding="utf-8")
    assert "Ümlauten" in text
    assert "🚀" in text


def test_quick_setup_rejects_symlinked_target(work):
    target = work.parent / "ziel.md"
    target.write_text("keep", encoding="utf-8")
    try:
        (work / "PROMPT.md").symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not permitted")
    with pytest.raises(OSError):
        wizard.quick_setup("Test")
    assert target.read_text(encoding="utf-8") == "keep"


def test_ask_text_returns_default_on_empty(monkeypatch):
    monkeypatch.setattr(builtins, "input", lambda _prompt: "")
    assert wizard.ask_text("Frage?", "standard") == "standard"


def test_ask_text_truncates_long_input(monkeypatch):
    monkeypatch.setattr(builtins, "input", lambda _prompt: "x" * 500)
    assert len(wizard.ask_text("Frage?")) == 200


def test_ask_text_aborts_on_eof(monkeypatch):
    def raise_eof(_prompt):
        raise EOFError

    monkeypatch.setattr(builtins, "input", raise_eof)
    with pytest.raises(SystemExit):
        wizard.ask_text("Frage?")


def test_ask_choice_single(monkeypatch):
    monkeypatch.setattr(builtins, "input", lambda _prompt: "2")
    assert wizard.ask_choice("Wahl?", ["a", "b", "c"]) == [1]


def test_ask_choice_multiple(monkeypatch):
    monkeypatch.setattr(builtins, "input", lambda _prompt: "1,3")
    assert wizard.ask_choice("Wahl?", ["a", "b", "c"], allow_multiple=True) == [0, 2]


def test_ask_choice_rejects_out_of_range_then_accepts(monkeypatch):
    answers = iter(["9", "1"])
    monkeypatch.setattr(builtins, "input", lambda _prompt: next(answers))
    assert wizard.ask_choice("Wahl?", ["a", "b"]) == [0]


def test_ask_choice_rejects_garbage(monkeypatch):
    answers = iter(["abc", "1"])
    monkeypatch.setattr(builtins, "input", lambda _prompt: next(answers))
    assert wizard.ask_choice("Wahl?", ["a"]) == [0]


def test_ask_choice_aborts_on_eof(monkeypatch):
    def raise_eof(_prompt):
        raise EOFError

    monkeypatch.setattr(builtins, "input", raise_eof)
    with pytest.raises(SystemExit):
        wizard.ask_choice("Wahl?", ["a"])


def test_show_templates_lists_all(capsys):
    wizard.show_templates()
    out = capsys.readouterr().out
    for template in wizard.TEMPLATES.values():
        assert template["name"] in out


def test_wizard_write_uses_guard(work, monkeypatch):
    import orchestrator_io

    monkeypatch.setattr(orchestrator_io, "is_safe_write_target", lambda _path: False)
    with pytest.raises(OSError):
        wizard._write_output_file(work / "PROMPT.md", "x", 1024)
    assert not (work / "PROMPT.md").exists()
