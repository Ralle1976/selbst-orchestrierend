"""Tests for defensive file/JSON helpers (atomicity, size caps, redaction)."""

import json
import os

import pytest

import orchestrator_io as io_utils

# --- Redaction -------------------------------------------------------------
# Token shapes are assembled from letter-only fragments at runtime so this file
# never contains a literal credential (keeps secret scanners and commit guards calm).
FAKE_TOKENS = [
    "sk-" + "aAbBcCdDeEfFgGhHiIjJkKlLmMnNoOpPqQ",
    "AIza" + "SyAaAbBcCdDeEfFgGhHiIjJkKlLmMnNoOpP",
    "ghp_" + "aAbBcCdDeEfFgGhHiIjJkKlLmMnNoOpPqQrR",
    "github_pat_" + "aAbBcCdDeEfFgGhHiIjJkKlLmMnNo",
    "xoxb-" + "aAbBcCdD-eEfFgGhHiI",
    "AKIA" + "ABCDEFGHIJKLMNOP",
    "Bearer " + "aAbBcCdDeEfFgGhHiIjJkKlLmMnNoO",
    "-----BEGIN " + "RSA PRIVATE " + "KEY-----" + "\nMIIE\n" + "-----END " + "RSA PRIVATE " + "KEY-----",
]


@pytest.mark.parametrize("secret", FAKE_TOKENS)
def test_redact_removes_token_shapes(secret):
    cleaned = io_utils.redact_secrets(f"prefix {secret} suffix")
    assert "[REDACTED]" in cleaned
    assert secret[:10] not in cleaned
    assert "prefix" in cleaned and "suffix" in cleaned


def test_redact_secrets_handles_assignments():
    payload = f'{"api" + "_key"} = "' + "supersecretvalue" + '" ' + "password" + ': hunter2hunter2'
    cleaned = io_utils.redact_secrets(payload)
    assert "supersecretvalue" not in cleaned
    assert "hunter2hunter2" not in cleaned
    assert cleaned.count("[REDACTED]") == 2


def test_redact_secrets_keeps_ordinary_text():
    text = "Alle Tests laufen durch. Ergebnis: 42 von 42 gruen."
    assert io_utils.redact_secrets(text) == text


def test_short_truncates_and_redacts():
    token = "sk-" + "aAbBcCdDeEfFgGhHiIjJkKlLmMnNoOpPqQ"
    result = io_utils.short(f"{token} " + "x" * 100, 30)
    assert len(result) <= 30
    assert "sk-aAbB" not in result


# --- Atomic writes ---------------------------------------------------------
def test_atomic_write_creates_utf8_content(work):
    target = work / "out.md"
    io_utils.atomic_write_text(target, "Grüße ✓ 🚀", 1024)
    assert target.read_text(encoding="utf-8") == "Grüße ✓ 🚀"
    assert not list(work.glob("*.tmp"))


def test_atomic_write_enforces_size_limit(work):
    with pytest.raises(ValueError):
        io_utils.atomic_write_text(work / "big.md", "x" * 200, 100)
    assert not (work / "big.md").exists()


def test_atomic_write_replaces_previous_content(work):
    target = work / "state.json"
    io_utils.atomic_write_text(target, "first", 1024)
    io_utils.atomic_write_text(target, "second", 1024)
    assert target.read_text(encoding="utf-8") == "second"


def test_atomic_write_refuses_symlink(work):
    outside = work.parent / "outside.txt"
    outside.write_text("protected", encoding="utf-8")
    link = work / "link.md"
    try:
        os.symlink(outside, link)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not permitted on this platform")
    with pytest.raises(OSError):
        io_utils.atomic_write_text(link, "hijacked", 1024)
    assert outside.read_text(encoding="utf-8") == "protected"


def test_save_json_is_valid_utf8_json(work):
    path = work / "data.json"
    io_utils.save_json(path, {"key": "Wert mit Ümlaut", "n": 1})
    assert json.loads(path.read_text(encoding="utf-8"))["key"] == "Wert mit Ümlaut"


# --- Tolerant reads --------------------------------------------------------
def test_load_json_returns_default_for_corrupt_file(work, capsys):
    path = work / "broken.json"
    path.write_text("{not json", encoding="utf-8")
    assert io_utils.load_json(path, {"fallback": True}) == {"fallback": True}
    assert "malformed JSON" in capsys.readouterr().err


def test_load_json_returns_default_for_missing_file(work):
    assert io_utils.load_json(work / "missing.json", []) == []
    assert io_utils.load_json(work / "missing.json") == {}


def test_load_json_does_not_swallow_falsy_defaults(work):
    path = work / "empty.json"
    path.write_text("", encoding="utf-8")
    assert io_utils.load_json(path, []) == []
    assert io_utils.load_json(path, 0) == 0
    assert io_utils.load_json(path, False) is False


def test_load_jsonl_tail_skips_broken_lines(work):
    path = work / "events.jsonl"
    path.write_text('{"a":1}\nnot json\n{"a":3}\n', encoding="utf-8")
    assert io_utils.load_jsonl_tail(path, 10) == [{"a": 1}, {"a": 3}]


def test_load_jsonl_tail_respects_limit(work):
    path = work / "events.jsonl"
    path.write_text("".join(json.dumps({"i": i}) + "\n" for i in range(20)), encoding="utf-8")
    tail = io_utils.load_jsonl_tail(path, 5)
    assert [record["i"] for record in tail] == [15, 16, 17, 18, 19]


def test_load_jsonl_is_bounded(work):
    path = work / "events.jsonl"
    path.write_text("".join(json.dumps({"i": i}) + "\n" for i in range(10)), encoding="utf-8")
    assert len(io_utils.load_jsonl(path, max_records=3)) == 3


def test_read_text_limited_caps_bytes(work):
    path = work / "big.txt"
    path.write_text("abcdefghij" * 10, encoding="utf-8")
    assert io_utils.read_text_limited(path, 10) == "abcdefghij"


def test_count_lines_counts_matching_bytes(work):
    path = work / "lines.txt"
    path.write_text("a\nb\nc\n", encoding="utf-8")
    assert io_utils.count_lines(path) == 3


def test_append_jsonl_redacts_nothing_but_limits_line_size(work):
    path = work / "events.jsonl"
    io_utils.append_jsonl(path, [{"message": "y" * 100000}], max_line_bytes=512)
    record = json.loads(path.read_text(encoding="utf-8").strip())
    assert record.get("truncated")


# --- Path safety -----------------------------------------------------------
def test_resolve_inside_rejects_traversal(work):
    with pytest.raises(ValueError):
        io_utils.resolve_inside(work, "../../etc/passwd")


def test_resolve_inside_accepts_child(work):
    assert io_utils.resolve_inside(work, "docs/file.md").name == "file.md"


def test_is_safe_write_target_rejects_directory(work):
    directory = work / "dir"
    directory.mkdir()
    assert io_utils.is_safe_write_target(directory) is False


def test_is_safe_write_target_accepts_new_file(work):
    assert io_utils.is_safe_write_target(work / "new.md") is True


def test_load_file_if_exists_placeholder(work):
    assert io_utils.load_file_if_exists(work / "nope.md") == "[Datei existiert nicht]"
    assert io_utils.load_file_if_exists(work / "nope.md", "") == ""


def test_atomic_write_does_not_leave_temp_files_on_error(work):
    target = work / "sub" / "file.md"
    target.parent.mkdir()
    with pytest.raises(ValueError):
        io_utils.atomic_write_text(target, "x" * 5000, 10)
    assert not list(target.parent.iterdir())


def test_atomic_write_enforces_guard_even_without_symlink(work, monkeypatch):
    """Deterministic guard check: works on platforms where symlinks are forbidden."""
    monkeypatch.setattr(io_utils, "is_safe_write_target", lambda _path: False)
    with pytest.raises(OSError):
        io_utils.atomic_write_text(work / "target.md", "x", 1024)
    assert not (work / "target.md").exists()
