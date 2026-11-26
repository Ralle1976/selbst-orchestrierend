"""Tests for the memory interface CLI (hermetic, no real home directory)."""

import json

import pytest

import memory_interface as memory_interface


def test_write_and_read_roundtrip(memory, capsys):
    memory_interface.write_knowledge("build", "ok")
    capsys.readouterr()
    assert memory_interface.read_knowledge("build") == "ok"
    payload = json.loads(capsys.readouterr().out)
    assert payload["success"] is True


def test_write_increments_version(memory):
    memory_interface.write_knowledge("k", "1")
    memory_interface.write_knowledge("k", "2")
    data = json.loads((memory / "knowledge.json").read_text(encoding="utf-8"))
    assert data["k"]["version"] == 2


def test_write_redacts_tokens(memory, capsys):
    token = "sk-" + "aAbBcCdDeEfFgGhHiIjJkKlLmMnNoOpPqQ"
    memory_interface.write_knowledge("secret", token)
    stored = (memory / "knowledge.json").read_text(encoding="utf-8")
    assert token not in stored
    assert "[REDACTED]" in stored


def test_read_missing_key(memory, capsys):
    assert memory_interface.read_knowledge("nope") is None
    assert json.loads(capsys.readouterr().out)["success"] is False


def test_read_knowledge_tolerates_plain_values(memory, capsys):
    (memory / "knowledge.json").write_text('{"legacy": "wert"}', encoding="utf-8")
    assert memory_interface.read_knowledge("legacy") == "wert"


def test_corrupt_knowledge_file_does_not_crash(memory, capsys):
    (memory / "knowledge.json").write_text("{broken", encoding="utf-8")
    assert memory_interface.read_knowledge("x") is None
    assert json.loads(capsys.readouterr().out)["success"] is False


def test_append_event_adds_timestamp(memory):
    memory_interface.append_event('{"action": "test"}')
    events = [json.loads(line) for line in (memory / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    assert events[0]["action"] == "test"
    assert "timestamp" in events[0]


def test_append_event_accepts_plain_text(memory):
    memory_interface.append_event("freitext")
    events = [json.loads(line) for line in (memory / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    assert events[0]["message"] == "freitext"


def test_append_event_bounds_input(memory):
    memory_interface.append_event("y" * 100_000)
    line = (memory / "events.jsonl").read_text(encoding="utf-8").strip()
    assert len(line.encode("utf-8")) <= 16 * 1024 + 100


def test_consolidation_flag_after_ten_events(memory):
    for i in range(10):
        memory_interface.append_event(json.dumps({"action": f"e{i}"}))
    assert (memory / ".needs_consolidation").exists()


def test_no_flag_before_threshold(memory):
    memory_interface.append_event('{"action": "one"}')
    assert not (memory / ".needs_consolidation").exists()


def test_get_context_contains_all_sections(memory, capsys):
    memory_interface.write_knowledge("k", "v")
    memory_interface.append_event('{"action": "gebaut"}')
    (memory / "summaries.json").write_text('{"latest_summary": "frueher"}', encoding="utf-8")
    context = memory_interface.get_context(1000)
    assert "Session Summary" in context
    assert "Current Knowledge" in context
    assert "Recent Events" in context
    assert "gebaut" in context


def test_get_context_respects_budget(memory):
    memory_interface.write_knowledge("k", "v" * 5000)
    context = memory_interface.get_context(100)
    assert len(context) <= 100 * 4 + len("\n...[truncated]")
    assert context.endswith("...[truncated]")


def test_get_context_tolerates_malformed_events(memory):
    (memory / "events.jsonl").write_text("kein json\n", encoding="utf-8")
    assert memory_interface.get_context(100) == ""


def test_get_context_handles_knowledge_without_value_key(memory):
    (memory / "knowledge.json").write_text('{"raw": {"other": 1}}', encoding="utf-8")
    assert "raw" in memory_interface.get_context(100)


def test_status_is_valid_json(memory, capsys):
    memory_interface.write_knowledge("a", "b")
    capsys.readouterr()
    memory_interface.show_status()
    status = json.loads(capsys.readouterr().out)
    assert status["knowledge_keys"] == 1
    assert status["event_count"] == 0


def test_status_survives_corrupt_summaries(memory, capsys):
    (memory / "summaries.json").write_text("{broken", encoding="utf-8")
    memory_interface.show_status()
    assert json.loads(capsys.readouterr().out)["events_since_consolidation"] == 0


@pytest.mark.parametrize("raw,expected", [(None, 4000), ("100", 100), ("1", 1), ("100000", 100000)])
def test_parse_max_tokens_valid(raw, expected):
    assert memory_interface.parse_max_tokens(raw) == expected


@pytest.mark.parametrize("raw", ["0", "-5", "abc", "100001", ""])
def test_parse_max_tokens_rejects_invalid(raw):
    with pytest.raises(ValueError):
        memory_interface.parse_max_tokens(raw)


def test_main_without_args_returns_error(capsys):
    assert memory_interface.main(["memory_interface.py"]) == 1
    assert "Usage" in capsys.readouterr().out


def test_main_context_rejects_bad_budget(capsys):
    assert memory_interface.main(["memory_interface.py", "context", "abc"]) == 2
    assert "max_tokens" in capsys.readouterr().err


def test_main_write_and_read(memory, capsys):
    assert memory_interface.main(["memory_interface.py", "write", "x", "y"]) == 0
    capsys.readouterr()
    assert memory_interface.main(["memory_interface.py", "read", "x"]) == 0
    assert json.loads(capsys.readouterr().out)["value"] == "y"


def test_main_unknown_command(capsys):
    assert memory_interface.main(["memory_interface.py", "wat"]) == 1
    assert "Usage" in capsys.readouterr().out
