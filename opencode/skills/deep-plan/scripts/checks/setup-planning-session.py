#!/usr/bin/env python3
"""Setup planning session for the OpenCode port of deep-plan.

This script:
1. Validates the spec file input
2. Determines the planning directory (parent of spec file)
3. Creates or loads deep_plan_config.json in the planning directory
4. Infers new vs resume from the files that already exist
5. Prints a step checklist and section progress as JSON

The Claude Code plugin also wrote task files to ~/.claude/tasks and needed a
session ID from a SessionStart hook. OpenCode has neither, so progress is
derived from planning files only. Re-run this script at any time to rebuild
the checklist (for example after compaction or in a new session).

Usage:
    uv run setup-planning-session.py --file "/path/to/spec.md" --plugin-root "/path/to/skill"
"""

import argparse
import json
import sys
from pathlib import Path

# Add parent to path for lib imports
sys.path.insert(0, str(Path(__file__).parent.parent))
from lib.config import get_or_create_session_config, save_session_config, ConfigError
from lib.sections import check_section_progress
from lib.steps import STEP_NAMES, batch_info, build_checklist

REVIEW_MODES = ["external_llm", "subagent", "skip"]


def scan_planning_files(planning_dir: Path) -> dict:
    """Scan planning directory for existing files."""
    files = {
        "research": (planning_dir / "claude-research.md").exists(),
        "interview": (planning_dir / "claude-interview.md").exists(),
        "spec": (planning_dir / "claude-spec.md").exists(),
        "plan": (planning_dir / "claude-plan.md").exists(),
        "integration_notes": (planning_dir / "claude-integration-notes.md").exists(),
        "plan_tdd": (planning_dir / "claude-plan-tdd.md").exists(),
        "reviews": [],
        "sections": [],
        "sections_index": False,
    }

    # Check for review files
    reviews_dir = planning_dir / "reviews"
    if reviews_dir.exists():
        files["reviews"] = [f.name for f in reviews_dir.glob("*.md")]

    # Check for section files
    sections_dir = planning_dir / "sections"
    if sections_dir.exists():
        files["sections"] = [f.name for f in sections_dir.glob("section-*.md")]
        files["sections_index"] = (sections_dir / "index.md").exists()

    return files


def infer_resume_step(files: dict, section_progress: dict) -> tuple[int | None, str]:
    """Infer which step to resume from based on files and section progress.

    Returns (resume_step, last_completed_description).
    Returns (None, "complete") if workflow is complete.
    Returns (6, "none") if fresh start.

    Step mapping (from SKILL.md):
    - 7: Execute research -> claude-research.md
    - 9: Save interview -> claude-interview.md
    - 10: Write spec -> claude-spec.md
    - 11: Generate plan -> claude-plan.md
    - 13: External review -> reviews/*.md
    - 14: Integrate feedback -> claude-integration-notes.md
    - 16: TDD approach -> claude-plan-tdd.md
    - 18: Create section index -> sections/index.md
    - 19: Check section progress (batches)
    - 20: Write section files -> sections/section-*.md
    - Complete: ALL sections written (not just index.md)

    IMPORTANT: Before resuming at a later step, we verify that prerequisite files
    exist. If a prerequisite is missing, we resume from the step that creates it.
    This prevents issues where Claude skipped a step but created later files.
    """
    # Check sections state - this is the final stage
    if files["sections_index"]:
        # PREREQUISITE CHECK: sections require claude-plan-tdd.md (from step 16)
        if not files["plan_tdd"]:
            # TDD plan missing but index exists - Claude skipped step 16
            # Resume at step 16 to create the TDD plan, then overwrite sections/
            return 16, "MISSING PREREQUISITE: claude-plan-tdd.md - OVERWRITE sections/ after creating TDD plan"

        section_state = section_progress["state"]

        if section_state == "complete":
            # All sections written - workflow complete
            return None, "complete"
        elif section_state in ("partial", "has_index"):
            # Index exists, sections started but not complete - resume at step 19
            # (check section progress and pick the next batch)
            progress = section_progress["progress"]
            next_section = section_progress["next_section"]
            return 19, f"sections {progress}, next: {next_section}"

    # Check in reverse order (highest step first) for pre-section stages
    if files["sections"]:
        # PREREQUISITE CHECK: section files require claude-plan-tdd.md
        if not files["plan_tdd"]:
            return 16, "MISSING PREREQUISITE: claude-plan-tdd.md - OVERWRITE sections/ after creating TDD plan"
        # Has section files but no index - resume at 18 to create index
        return 18, "section files exist but no index"

    if files["plan_tdd"]:
        # TDD plan done - resume at 17 (context check before split)
        return 17, "TDD plan complete"

    if files["integration_notes"]:
        # PREREQUISITE CHECK: integration notes require plan
        if not files["plan"]:
            return 11, "MISSING PREREQUISITE: claude-plan.md - OVERWRITE claude-integration-notes.md after creating plan"
        # Integration done - resume at 15 (user review)
        return 15, "feedback integrated"

    if files["reviews"]:
        # PREREQUISITE CHECK: reviews require plan
        if not files["plan"]:
            return 11, "MISSING PREREQUISITE: claude-plan.md - OVERWRITE reviews/ after creating plan"
        # Reviews done - resume at 14 (integrate feedback)
        return 14, "external review complete"

    if files["plan"]:
        # PREREQUISITE CHECK: plan requires spec
        if not files["spec"]:
            return 10, "MISSING PREREQUISITE: claude-spec.md - OVERWRITE claude-plan.md after creating spec"
        # Plan done - resume at 12 (context check before review)
        return 12, "implementation plan complete"

    if files["spec"]:
        # PREREQUISITE CHECK: spec requires interview
        if not files["interview"]:
            return 9, "MISSING PREREQUISITE: claude-interview.md - OVERWRITE claude-spec.md after creating interview"
        # Spec done - resume at 11 (generate plan)
        return 11, "spec complete"

    if files["interview"]:
        # Interview done - resume at 10 (write spec)
        # Note: research is optional, so no prerequisite check here
        return 10, "interview complete"

    if files["research"]:
        # Research done - resume at 8 (interview)
        return 8, "research complete"

    # No files - fresh start at step 6
    return 6, "none"


def build_files_summary(files: dict, section_progress: dict) -> list[str]:
    """Build a list of found files for display."""
    summary = []
    if files["research"]:
        summary.append("claude-research.md")
    if files["interview"]:
        summary.append("claude-interview.md")
    if files["spec"]:
        summary.append("claude-spec.md")
    if files["plan"]:
        summary.append("claude-plan.md")
    if files["integration_notes"]:
        summary.append("claude-integration-notes.md")
    if files["plan_tdd"]:
        summary.append("claude-plan-tdd.md")
    if files["reviews"]:
        summary.append(f"reviews/ ({len(files['reviews'])} files)")
    if files["sections"] or files["sections_index"]:
        progress = section_progress["progress"]
        state = section_progress["state"]
        if state == "complete":
            summary.append(f"sections/ ({progress} complete)")
        elif files["sections_index"]:
            summary.append(f"sections/ ({progress}, {state})")
        else:
            count = len(files['sections'])
            summary.append(f"sections/ ({count} files, no index)")
    return summary


def fail(error: str, **extra) -> int:
    print(json.dumps({"success": False, "mode": "error", "error": error, **extra}, indent=2))
    return 1


def main():
    parser = argparse.ArgumentParser(description="Setup planning session for deep-plan workflow")
    parser.add_argument(
        "--file",
        required=True,
        help="Path to spec file (planning dir is inferred from parent)"
    )
    parser.add_argument(
        "--plugin-root",
        required=True,
        help="Path to the deep-plan skill directory (contains config.json)"
    )
    parser.add_argument(
        "--review-mode",
        choices=REVIEW_MODES,
        default="external_llm",
        help="How plan review should be performed (default: external_llm)"
    )
    args = parser.parse_args()

    file_path = Path(args.file)
    plugin_root = Path(args.plugin_root)

    # Handle relative paths
    if not file_path.is_absolute():
        file_path = Path.cwd() / file_path

    # Spec file must exist (it's the input to the planning workflow)
    if not file_path.exists():
        return fail(f"Spec file not found: {file_path}")

    # Check if it's a directory (not allowed)
    if file_path.is_dir():
        return fail(f"Expected a spec file, got a directory: {file_path}")

    # Spec file must have content
    if file_path.stat().st_size == 0:
        return fail(f"Spec file is empty: {file_path}")

    # Planning dir is always the parent of the spec file
    planning_dir = file_path.parent

    # Create or validate session config
    try:
        session_config, config_created = get_or_create_session_config(
            planning_dir=planning_dir,
            plugin_root=str(plugin_root),
            initial_file=str(file_path),
        )
    except ConfigError as e:
        return fail(f"Session config error: {e}")

    # review_mode: CLI arg for new sessions, stored value on resume
    if config_created:
        review_mode = args.review_mode
        session_config["review_mode"] = review_mode
        save_session_config(planning_dir, session_config)
    else:
        review_mode = session_config.get("review_mode", args.review_mode)

    files_found = scan_planning_files(planning_dir)
    section_progress = check_section_progress(planning_dir)
    resume_step, last_completed = infer_resume_step(files_found, section_progress)
    files_summary = build_files_summary(files_found, section_progress)

    if resume_step is None:
        mode = "complete"
    elif resume_step == 6 and not files_summary:
        mode = "new"
    else:
        mode = "resume"

    if mode == "resume":
        step_name = STEP_NAMES.get(resume_step, f"Step {resume_step}")
        message = f"Resuming from step {resume_step} ({step_name}). Last completed: {last_completed}"
    elif mode == "complete":
        message = "Planning workflow complete - all sections written"
    else:
        message = f"Starting new planning session in: {planning_dir}"

    result = {
        "success": True,
        "mode": mode,
        "planning_dir": str(planning_dir),
        "initial_file": str(file_path),
        "plugin_root": str(plugin_root),
        "review_mode": review_mode,
        "context_check_enabled": session_config.get("context", {}).get("check_enabled", True),
        "resume_from_step": resume_step,
        "message": message,
        "files_found": files_summary,
        "checklist": build_checklist(resume_step),
    }

    if section_progress["index_exists"]:
        result["sections"] = {
            "state": section_progress["state"],
            "progress": section_progress["progress"],
            "defined_sections": section_progress["defined_sections"],
            "missing_sections": section_progress["missing_sections"],
            "index_error": section_progress["index_format"].get("error"),
            **batch_info(
                section_progress["defined_sections"],
                section_progress["missing_sections"],
            ),
        }

    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
