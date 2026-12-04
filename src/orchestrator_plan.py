#!/usr/bin/env python3
"""Pure functions for Ralph plan/prompt handling.

Everything here is deterministic and side-effect free so it can be unit tested
without files, network or an LLM.
"""

import re
from typing import List, Tuple

CHECKBOX_RE = re.compile(r"^\s*-\s*\[( |x|X)\]\s*(.+?)\s*$")
PHASE_RE = re.compile(r"^##\s+", re.MULTILINE)

MAX_TASK_LENGTH = 500


def count_tasks(plan_text: str) -> Tuple[int, int]:
    """Return (completed, pending) for a markdown checkbox plan."""
    completed = pending = 0
    for line in (plan_text or "").splitlines():
        match = CHECKBOX_RE.match(line)
        if not match:
            continue
        if match.group(1).lower() == "x":
            completed += 1
        else:
            pending += 1
    return completed, pending


def extract_between(response: str, start_marker: str, end_marker: str, max_bytes: int) -> str:
    """Extract the section between two markers, tolerating malformed output.

    Returns "" when a marker is missing, duplicated in the wrong order, or the
    section is empty/oversized.
    """
    if not response:
        return ""
    start = response.find(start_marker)
    if start < 0:
        return ""
    start += len(start_marker)
    end = response.find(end_marker, start)
    if end < 0:
        return ""
    section = response[start:end].strip()
    if len(section.encode("utf-8")) > max_bytes:
        return ""
    return section


def sanitize_task_text(text: str) -> str:
    """Normalise a user supplied task for a single markdown checkbox line."""
    cleaned = " ".join((text or "").split())
    cleaned = cleaned.replace("[", "(").replace("]", ")")
    if len(cleaned) > MAX_TASK_LENGTH:
        cleaned = cleaned[: MAX_TASK_LENGTH - 3] + "..."
    return cleaned


def add_task_to_plan(plan_text: str, task: str, marker: str = "(Prioritaet: NEU)") -> str:
    """Insert a new unchecked task into an existing plan.

    The task is appended to the first phase section so it inherits the current
    priority order; when the plan has no phase heading a dedicated section is
    appended. Existing lines (especially completed ones) stay untouched.
    """
    cleaned = sanitize_task_text(task)
    if not cleaned:
        raise ValueError("Aufgabentext darf nicht leer sein")

    new_line = f"- [ ] {cleaned} {marker}"
    plan = plan_text or ""

    if f"[ ] {cleaned}" in plan or f"[x] {cleaned}" in plan:
        raise ValueError("Aufgabe steht bereits im Plan")

    if "# Task" not in plan and "# " not in plan.strip():
        plan = "# Task-Liste\n\n" + plan

    headings = list(PHASE_RE.finditer(plan))
    if not headings:
        return plan.rstrip("\n") + "\n\n## Zusätzliche Aufgaben\n" + new_line + "\n"

    insert_at = _insertion_point(plan, headings[0].start())
    head = plan[:insert_at]
    tail = plan[insert_at:]
    if not head.endswith("\n"):
        head += "\n"
    return head + new_line + "\n" + tail.lstrip("\n")


def _insertion_point(plan: str, section_start: int) -> int:
    """End of the last checkbox line inside the section starting at section_start."""
    next_heading = PHASE_RE.search(plan, section_start + 1)
    section_end = next_heading.start() if next_heading else len(plan)
    section = plan[section_start:section_end]
    last_checkbox_end = None
    offset = section_start
    for line in section.splitlines(keepends=True):
        if CHECKBOX_RE.match(line.rstrip("\n")):
            last_checkbox_end = offset + len(line)
        offset += len(line)
    if last_checkbox_end is None:
        heading_end = section_start + len(section.splitlines(keepends=True)[0]) if section else section_start
        return heading_end
    return last_checkbox_end


def missing_tasks(plan_text: str) -> List[str]:
    """Pending task descriptions (without the checkbox syntax)."""
    pending = []
    for line in (plan_text or "").splitlines():
        match = CHECKBOX_RE.match(line)
        if match and match.group(1) == " ":
            pending.append(match.group(2))
    return pending


def looks_like_plan(response: str) -> bool:
    """Guard before overwriting @fix_plan.md with an LLM answer."""
    if not response or not response.strip():
        return False
    if "[ ]" not in response and "[x]" not in response and "[X]" not in response:
        return False
    return "#" in response
