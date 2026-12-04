"""Tests for the bounded provider CLI wrapper - no subprocess is ever spawned."""

import json
import subprocess

import pytest

import orchestrator_cli_client as llm


class _Completed:
    def __init__(self, returncode=0):
        self.returncode = returncode


def test_run_cli_reports_missing_cli(work):
    ok, stdout, error = llm.run_cli(work / "missing-cli", {"prompt": "x"})
    assert ok is False
    assert stdout == ""
    assert "nicht gefunden" in error
    assert "orchestrate doctor" in error


def test_run_cli_success_uses_list_form_and_timeout(monkeypatch, fake_cli):
    captured = {}

    def fake_run(args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs
        kwargs["stdout"].write(b'{"success": true, "output": "antwort"}')
        kwargs["stdout"].flush()
        return _Completed(0)

    monkeypatch.setattr(llm.subprocess, "run", fake_run)
    ok, stdout, error = llm.run_cli(fake_cli, {"prompt": "hi"})
    assert ok is True
    assert error == ""
    assert json.loads(stdout)["output"] == "antwort"
    assert isinstance(captured["args"], list)
    assert captured["args"][0] == "node"
    assert captured["kwargs"]["timeout"] > 0
    assert captured["kwargs"]["check"] is False


def test_run_cli_timeout(monkeypatch, fake_cli):
    def fake_run(args, **kwargs):
        raise subprocess.TimeoutExpired(cmd=args, timeout=kwargs.get("timeout", 1))

    monkeypatch.setattr(llm.subprocess, "run", fake_run)
    ok, _stdout, error = llm.run_cli(fake_cli, {})
    assert ok is False
    assert "Timeout" in error


def test_run_cli_missing_node_binary(monkeypatch, fake_cli):
    def fake_run(args, **kwargs):
        raise FileNotFoundError("node not installed")

    monkeypatch.setattr(llm.subprocess, "run", fake_run)
    ok, _stdout, error = llm.run_cli(fake_cli, {})
    assert ok is False
    assert "Could not start CLI" in error


def test_run_cli_redacts_stderr(monkeypatch, fake_cli):
    token = "sk-" + "aAbBcCdDeEfFgGhHiIjJkKlLmMnNoOpPqQ"

    def fake_run(args, **kwargs):
        kwargs["stderr"].write(f"auth failed for {token}\n".encode())
        kwargs["stderr"].flush()
        return _Completed(1)

    monkeypatch.setattr(llm.subprocess, "run", fake_run)
    ok, _stdout, error = llm.run_cli(fake_cli, {})
    assert ok is False
    assert token not in error
    assert "[REDACTED]" in error


def test_run_cli_caps_huge_stdout(monkeypatch, fake_cli):
    def fake_run(args, **kwargs):
        kwargs["stdout"].write(b"x" * 5_000_000)
        kwargs["stdout"].flush()
        return _Completed(0)

    monkeypatch.setattr(llm.subprocess, "run", fake_run)
    ok, stdout, _error = llm.run_cli(fake_cli, {})
    assert ok is True
    assert len(stdout.encode()) <= 1024 * 1024


# --- Response parsing ------------------------------------------------------
def test_parse_cli_response_plain_json():
    assert llm.parse_cli_response('{"success": true, "output": "ok"}') == "ok"


def test_parse_cli_response_tolerates_banner():
    payload = 'banner line\n{"success": true, "output": "ok"}'
    assert llm.parse_cli_response(payload) == "ok"


def test_parse_cli_response_returns_none_on_error_flag():
    assert llm.parse_cli_response('{"success": false, "output": "nope"}') is None


def test_parse_cli_response_returns_none_for_garbage():
    assert llm.parse_cli_response("not json at all") is None
    assert llm.parse_cli_response("") is None
    assert llm.parse_cli_response(None) is None


def test_parse_cli_response_ignores_non_object_json():
    assert llm.parse_cli_response('["a", "b"]') is None


def test_parse_cli_response_requires_string_output():
    assert llm.parse_cli_response('{"success": true, "output": 5}') is None


def test_call_llm_without_cli_raises_with_the_remedy(work):
    with pytest.raises(llm.LlmError) as excinfo:
        llm.call_llm("prompt", cli_path=work / "nope")
    message = str(excinfo.value)
    assert "nope" in message
    assert "provider-clis/install.py" in message
    assert "orchestrate doctor" in message


def test_call_llm_returns_output(monkeypatch, fake_cli):
    monkeypatch.setattr(
        llm, "run_cli", lambda *_a, **_k: (True, '{"success": true, "output": "fertig"}', "")
    )
    assert llm.call_llm("prompt", cli_path=fake_cli) == "fertig"


def test_node_available_handles_missing_binary(monkeypatch):
    def fake_run(*_a, **_k):
        raise FileNotFoundError

    monkeypatch.setattr(llm.subprocess, "run", fake_run)
    assert llm.node_available("definitely-not-a-binary") is False


def test_env_flag_parsing(monkeypatch):
    monkeypatch.setenv("FLAG_X", "yes")
    assert llm.env_flag("FLAG_X") is True
    monkeypatch.setenv("FLAG_X", "0")
    assert llm.env_flag("FLAG_X") is False
    monkeypatch.delenv("FLAG_X")
    assert llm.env_flag("FLAG_X", True) is True
