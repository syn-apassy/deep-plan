"""Workflow step definitions for the OpenCode port of deep-plan.

The Claude Code plugin tracked progress with Claude Code Task files under
~/.claude/tasks. OpenCode has no equivalent task store, so this port derives
progress from the files in the planning directory and reports it as a
checklist. Re-running setup-planning-session.py at any time rebuilds the
checklist, which is how the agent recovers after compaction or a new session.
"""

from __future__ import annotations

# Maximum section-writer subagents launched in parallel per batch.
BATCH_SIZE = 7

# Steps 6-22 are the main workflow (steps 1-4 are setup in SKILL.md).
STEP_NAMES: dict[int, str] = {
    6: "Research decision",
    7: "Execute research",
    8: "Detailed interview",
    9: "Save interview transcript",
    10: "Write initial spec",
    11: "Generate implementation plan",
    12: "Context check (pre-review)",
    13: "External review",
    14: "Integrate external feedback",
    15: "User review of integrated plan",
    16: "Apply TDD approach",
    17: "Context check (pre-split)",
    18: "Create section index",
    19: "Check section progress",
    20: "Write section files",
    21: "Final verification",
    22: "Output summary",
}

# Reference file to read before each step (relative to references/).
STEP_REFERENCES: dict[int, str | None] = {
    6: "research-protocol.md",
    7: "research-protocol.md",
    8: "interview-protocol.md",
    9: "interview-protocol.md",
    10: None,
    11: "plan-writing.md",
    12: "context-check.md",
    13: "external-review.md",
    14: "external-review.md",
    15: None,
    16: "tdd-approach.md",
    17: "context-check.md",
    18: "section-index.md",
    19: "section-splitting.md",
    20: "section-splitting.md",
    21: "section-splitting.md",
    22: None,
}

# Planning-directory artifact that each step produces, if any.
STEP_OUTPUTS: dict[int, str | None] = {
    7: "claude-research.md",
    9: "claude-interview.md",
    10: "claude-spec.md",
    11: "claude-plan.md",
    13: "reviews/",
    14: "claude-integration-notes.md",
    16: "claude-plan-tdd.md",
    18: "sections/index.md",
    20: "sections/section-*.md",
}


def build_checklist(resume_step: int | None) -> list[dict]:
    """Build the step checklist from the inferred resume step.

    Args:
        resume_step: Step to resume from, or None when the workflow is complete.

    Returns:
        One dict per step with step, name, status (done/current/pending),
        reference, and output.
    """
    checklist = []
    for step, name in STEP_NAMES.items():
        if resume_step is None or step < resume_step:
            status = "done"
        elif step == resume_step:
            status = "current"
        else:
            status = "pending"
        checklist.append({
            "step": step,
            "name": name,
            "status": status,
            "reference": STEP_REFERENCES.get(step),
            "output": STEP_OUTPUTS.get(step),
        })
    return checklist


def batch_info(defined_sections: list[str], missing_sections: list[str]) -> dict:
    """Compute batch numbers for section writing.

    Batches are fixed slices of the manifest order so batch numbers stay stable
    across resumes. next_batch is the first batch with a missing section.
    """
    total_batches = (len(defined_sections) + BATCH_SIZE - 1) // BATCH_SIZE
    missing = set(missing_sections)
    next_batch = None
    for batch in range(1, total_batches + 1):
        chunk = defined_sections[(batch - 1) * BATCH_SIZE: batch * BATCH_SIZE]
        if any(section in missing for section in chunk):
            next_batch = batch
            break
    return {
        "batch_size": BATCH_SIZE,
        "total_batches": total_batches,
        "next_batch": next_batch,
    }
