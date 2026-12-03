"""Tests for the prompt templates.

The wording of a prompt is part of the product contract: the init template
decides which sections the LLM has to produce, so a shortened template silently
downgrades every generated plan.
"""

import orchestrator_prompts as prompts


def test_init_prompt_asks_for_all_three_phases():
    """The task list must keep its three phases."""
    prompt = prompts.init_prompt("Baue eine App", "kein Kontext")
    assert "## Phase 1: [Name]" in prompt
    assert "## Phase 2: [Name]" in prompt
    assert "## Phase 3: [Name]" in prompt


def test_init_prompt_keeps_the_requirement_sections():
    """The requirement, constraint and exit-criteria sections must survive."""
    prompt = prompts.init_prompt("Baue eine App", "kein Kontext")
    assert "2. [Anforderung 2]" in prompt
    assert "- [Vorgabe 2]" in prompt
    assert "- [Weitere Kriterien]" in prompt
    assert "## Wichtige Hinweise" in prompt


def test_init_prompt_asks_to_integrate_the_known_context():
    prompt = prompts.init_prompt("Baue eine App", "kein Kontext")
    assert "Integriere das bisherige Wissen" in prompt


def test_init_prompt_embeds_the_context_and_the_task():
    prompt = prompts.init_prompt("Baue eine App", "Kontextblock")
    assert "Baue eine App" in prompt
    assert "Kontextblock" in prompt
