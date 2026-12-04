#!/usr/bin/env python3
"""Central configuration for the orchestrator.

All paths and limits live here so the rest of the code holds no magic values.
Every path can be redirected through an environment variable, which keeps the
test suite fully hermetic (no writes into the real home directory).
"""

import os
import sys
from pathlib import Path

# Roughly 4 characters per token, used for cheap context budgeting.
CHARS_PER_TOKEN = 4

# --- Size limits -----------------------------------------------------------
# Files written from LLM output are capped, so a runaway or prompt-injected
# model response cannot fill the disk.
MAX_PROMPT_BYTES = 256 * 1024
MAX_PLAN_BYTES = 256 * 1024
MAX_HINT_BYTES = 8 * 1024
MAX_STATUS_BYTES = 64 * 1024
MAX_EVENT_LINE_BYTES = 16 * 1024
MAX_CLI_STDOUT_BYTES = 1024 * 1024
MAX_CLI_STDERR_BYTES = 8 * 1024
MAX_JSONL_TAIL = 500

# --- Runtime limits --------------------------------------------------------
LLM_TIMEOUT_SECONDS = 180
CONSOLIDATOR_TIMEOUT_SECONDS = 180
WATCH_STALL_INTERVENTIONS = 3
MAX_EVENT_COUNT = 100_000

# Subscription tier: "pro" or "free". Drives the provider daily limits and the
# consolidation cadence (the README documents a 5 minute cadence for Pro).
GEMINI_TIER = os.getenv("GEMINI_TIER", "pro")


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value >= 0 else default


def _path_env(name: str, default: Path) -> Path:
    raw = os.getenv(name)
    if raw:
        return Path(raw).expanduser()
    return default


MEMORY_DIR = _path_env("ORCHESTRATOR_MEMORY_DIR", Path.home() / ".claude-memory")
CLI_DIR = _path_env("ORCHESTRATOR_CLI_DIR", Path.home() / ".claude" / "commands")

# Pro subscriptions have the headroom for the documented 5 minute consolidation
# cadence; the free tier polls every 15 minutes instead.
def consolidation_interval(tier: str = GEMINI_TIER) -> int:
    """Return the consolidation cadence in seconds for a subscription tier."""
    return 300 if tier == "pro" else 900


CONSOLIDATOR_INTERVAL_SECONDS = _int_env(
    "ORCHESTRATOR_CONSOLIDATOR_INTERVAL",
    consolidation_interval(),
)

EVENTS_FILE = MEMORY_DIR / "events.jsonl"
KNOWLEDGE_FILE = MEMORY_DIR / "knowledge.json"
SUMMARIES_FILE = MEMORY_DIR / "summaries.json"
AGENT_STATES_FILE = MEMORY_DIR / "agent_states.json"
PROVIDER_STATUS_FILE = MEMORY_DIR / "provider_status.json"
ORCHESTRATOR_LOG = MEMORY_DIR / "orchestrator_decisions.jsonl"
CONSOLIDATION_FLAG = MEMORY_DIR / ".needs_consolidation"
WATCH_PID_FILE = MEMORY_DIR / ".orchestrator_watch.pid"
CONSOLIDATOR_PID_FILE = MEMORY_DIR / ".consolidator.pid"

# Project files, always relative to the current working directory.
PROMPT_FILE = Path("PROMPT.md")
FIX_PLAN_FILE = Path("@fix_plan.md")
AGENT_FILE = Path("@AGENT.md")
ORCHESTRATOR_HINTS = Path(".orchestrator_hints.md")
RALPH_STATUS_FILE = Path(".ralph_status.json")
STATUS_FILE = Path("status.json")
PROGRESS_FILE = Path("progress.json")

# --- Tunables (env-overridable for tests) ----------------------------------
WATCH_INTERVAL = _int_env("ORCHESTRATOR_WATCH_INTERVAL", 60)
STALL_THRESHOLD = _int_env("ORCHESTRATOR_STALL_THRESHOLD", 180)
MAX_STALL_INTERVENTIONS = _int_env("ORCHESTRATOR_MAX_STALL_INTERVENTIONS", WATCH_STALL_INTERVENTIONS)
# 0 means "run until stopped"; tests set a positive value to terminate the loop.
MAX_WATCH_ITERATIONS = _int_env("ORCHESTRATOR_MAX_WATCH_ITERATIONS", 0)

# The interpreter that starts the product. Windows ships "python", most
# other systems "python3" - a remedy that names the wrong one is no
# remedy at all.
PYTHON_COMMAND = "python" if sys.platform == "win32" else "python3"

GEMINI_CLI_NAME = "gemini-cli"
NODE_BIN = os.getenv("ORCHESTRATOR_NODE_BIN", "node")


def cli_dir() -> Path:
    """Resolve the directory the provider wrappers live in."""
    return _path_env("ORCHESTRATOR_CLI_DIR", CLI_DIR)


def gemini_cli_path() -> Path:
    """Resolve the Gemini CLI wrapper at call time (env may change per test)."""
    return cli_dir() / GEMINI_CLI_NAME


def memory_dir() -> Path:
    """Resolve the memory directory at call time."""
    return _path_env("ORCHESTRATOR_MEMORY_DIR", MEMORY_DIR)
