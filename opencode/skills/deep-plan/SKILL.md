---
name: deep-plan
description: Creates detailed, sectionized, TDD-oriented implementation plans through research, stakeholder interviews, and multi-LLM review. Use when planning features that need thorough pre-implementation analysis, or when the user runs /deep-plan with a spec file.
license: MIT
compatibility: OpenCode V2. Requires uv (Python 3.11+) and jq. Gemini or OpenAI API key optional for external review.
---

# Deep Planning Skill (OpenCode)

Orchestrates a multi-step planning process: Research → Interview → External LLM Review → TDD Plan → Section Splitting

## OpenCode Tool Map

This workflow uses these OpenCode tools:

| Need | Tool |
|------|------|
| Ask the user (multiple choice, free text always allowed) | `question` |
| Run scripts | `shell` |
| Launch a child agent | `subagent` (always runs in the background; you get a `<subagent>` message when each child goes idle) |
| Read, write files | `read`, `write`, `edit` |
| Web research | `websearch`, `webfetch` (inside the `general` subagent) |

Subagents used by this skill:
- `explore` (built-in): codebase research
- `general` (built-in): web research
- `deep-plan-reviewer` (installed with this skill): read-only plan review
- `deep-plan-section-writer` (installed with this skill): writes one section file

## CRITICAL: First Actions

**BEFORE using any other tools**, do these in order:

### 1. Print Intro and Validate Environment

Print intro banner immediately:
```
⚠️  CONTEXT WARNING: This workflow is token-intensive. Consider starting in a fresh session.

═══════════════════════════════════════════════════════════════
DEEP-PLAN: AI-Assisted Implementation Planning (OpenCode)
═══════════════════════════════════════════════════════════════
Research → Interview → External LLM Review → TDD Plan

DEEP-PLAN starts by running `validate-env.sh`. This script:
  - Checks env for external LLM auth values
  - Validates external LLM access by running tiny prompt(s) programmatically

SECURITY:
  - `validate-env.sh` reads secret auth values in order to validate LLM access
  - It never publishes these values or exposes them to the agent

 Note: DEEP-PLAN will write many .md files to the planning directory you pass it
```

**Locate the skill directory.** When this skill loaded, OpenCode printed a line `Base directory for this skill: <path>`. That path is `plugin_root` for every script below. It contains `config.json`, `scripts/`, `prompts/`, and `references/`.

Run:
```bash
bash <plugin_root>/scripts/checks/validate-env.sh
```

**Only if the base directory is missing or the script is not there**, search for it:
```bash
find ~/.config/opencode/skills "$(pwd)/.opencode/skills" -name "validate-env.sh" -path "*deep-plan*/scripts/checks/*" -type f 2>/dev/null | head -1
```

**Parse the JSON output:**
```json
{
  "valid": true,
  "errors": [],
  "warnings": [],
  "gemini_auth": "api_key",
  "openai_auth": true,
  "plugin_root": "/path/to/skills/deep-plan"
}
```

**Store `plugin_root`** from the JSON output. It is used throughout the workflow.

### 2. Handle Environment Errors

If `valid == false`:
- Show the errors to the user

**If errors are critical** (uv not installed, plugin root not found):
- Stop the workflow. User must fix these before proceeding.

**If errors are ONLY about missing LLM credentials** (gemini_auth is null AND openai_auth is false), use the `question` tool:
```
question: "No external LLMs configured. How should plan review be handled?"
header: "Plan review"
options:
  - label: "Use a reviewer subagent (Recommended)"
    description: "Launch the deep-plan-reviewer subagent to review the plan"
  - label: "Exit to configure LLMs"
    description: "Stop to set up Gemini/OpenAI credentials"
  - label: "Skip external review"
    description: "Proceed without any external plan review"
```

**Store the choice as `review_mode`:**
- "Use a reviewer subagent" → `review_mode = "subagent"`
- "Skip external review" → `review_mode = "skip"`
- "Exit to configure LLMs" → stop the workflow
- Default (LLMs available) → `review_mode = "external_llm"`

```
Environment validated:
  Gemini: {gemini_auth or "not configured"}
  OpenAI: {openai_auth ? "configured" : "not configured"}
  Review mode: {review_mode}
```

### 3. Validate Spec File Input

**Check if the user provided a spec file path (the `/deep-plan` argument or an attached file) AND it ends with `.md`.** A leading `@` on the path is not part of the path. Remove it.

If NO path was provided OR the path doesn't end with `.md`, output this and STOP:
```
═══════════════════════════════════════════════════════════════
DEEP-PLAN: Spec File Required
═══════════════════════════════════════════════════════════════

This skill requires a markdown spec file path (must end with .md).
The planning directory is inferred from the spec file's parent directory.

To start a NEW plan:
  1. Create a markdown spec file describing what you want to build
  2. It can be as detailed or as vague as you like
  3. Place it in a directory where deep-plan can save planning files
  4. Run: /deep-plan path/to/your-spec.md

To RESUME an existing plan:
  1. Run: /deep-plan path/to/your-spec.md

Example: /deep-plan planning/my-feature-spec.md
═══════════════════════════════════════════════════════════════
```
**Do not continue. Wait for user to re-invoke with a .md file path.**

### 4. Setup Planning Session

Run:
```bash
uv run --no-project {plugin_root}/scripts/checks/setup-planning-session.py \
  --file "<file_path>" \
  --plugin-root "{plugin_root}" \
  --review-mode "{review_mode}"
```

Note: `review_mode` is from Step 2. If LLMs are available, use `external_llm` (or omit the flag).

This script:
1. Validates the spec file exists and has content
2. Creates `deep_plan_config.json` in the planning directory with `plugin_root`, `planning_dir`, `initial_file`, and `review_mode`
3. Detects whether this is a new, resume, or complete session from the files that exist
4. Prints a `checklist` of steps 6-22 with status `done`, `current`, or `pending`
5. If `sections/index.md` exists, prints `sections` with progress and batch numbers

**If `success == false`:** Display the error and stop:
```
═══════════════════════════════════════════════════════════════
DEEP-PLAN: Setup Failed
═══════════════════════════════════════════════════════════════
Error: {error}

Please fix the issue and re-run: /deep-plan path/to/your-spec.md
═══════════════════════════════════════════════════════════════
```
**Do not continue. Wait for user to fix the issue and re-invoke.**

Common errors:
- "Spec file not found" → User provided a path to a file that doesn't exist
- "Spec file is empty" → User provided an empty file with no content
- "Expected a spec file, got a directory" → User provided a directory path instead of a file

**Session context.** Keep these values from the output for the rest of the workflow: `plugin_root`, `planning_dir`, `initial_file`, `review_mode`, `context_check_enabled`. They are also stored in `{planning_dir}/deep_plan_config.json`.

**Progress tracking.** OpenCode has no persistent task list, so the planning files are the progress record. Print the checklist as a compact table (step, name, status). At the start of each later step, print a one-line banner: `STEP N/22: <name>`.

Print status:
```
Planning directory: {planning_dir}
Mode: {mode}
```

If `mode == "complete"`: print the Output Summary (step 22) and stop.

If `mode == "resume"`:
```
Resuming from step {resume_from_step}
To start fresh, delete the planning directory files.
```

If resuming, **skip to step {resume_from_step}** in the workflow below. Read the reference file that the checklist names for that step first.

---

### Workflow

**Note:** All scripts use `{plugin_root}` from step 1.

### 6. Research Decision

Read `{plugin_root}/references/research-protocol.md` for details.

1. Read the spec file (`initial_file`)
2. Extract potential research topics from the spec content (technologies, patterns, integrations)
3. Ask user about codebase research needs (existing code to analyze?)
4. Ask user about web research needs (present derived topics as multi-select options)
5. Record which research types to perform in step 7

**Always include testing** - either research existing test setup (codebase) or ask about preferences (new project).

### 7. Execute Research

Read `{plugin_root}/references/research-protocol.md` for details.

Based on decisions from step 6, launch research subagents with the `subagent` tool:
- **Codebase research:** agent `explore`
- **Web research:** agent `general`

If both are needed, launch both in the same message. Subagents run in the background. **Wait until you have received the result message for every subagent you launched** before you continue. Do not end your turn with a summary while children are still running.

**Important:** Subagents return their findings. They do NOT write files. After you collect results from all subagents, combine them and write `<planning_dir>/claude-research.md`.

Skip this step entirely if user chose no research in step 6.

### 8. Detailed Interview

Read `{plugin_root}/references/interview-protocol.md` for details.

Run in the main session (the `question` tool needs the user). The interview should be informed by:
- The initial spec (from `initial_file`)
- Research findings (from step 7, if any research was done)

### 9. Save Interview Transcript

Write Q&A to `<planning_dir>/claude-interview.md`

### 10. Write Initial Spec

Combine into `<planning_dir>/claude-spec.md`:
- **Initial input** (the `initial_file`)
- **Research findings** (if step 7 was done)
- **Interview answers** (from step 8)

This synthesizes the user's raw requirements into a complete specification.

### 11. Generate Implementation Plan

Read `{plugin_root}/references/plan-writing.md` before writing anything.

Create detailed plan → `<planning_dir>/claude-plan.md`

**CRITICAL CONSTRAINTS** (from plan-writing.md):
- Plans are **prose documents**, not code
- **ZERO full function implementations** - that's the implementer's job

Write for an unfamiliar reader. The plan must be fully self-contained - an engineer or LLM with no prior context should understand *what* we're building, *why*, and *how* just from reading this document. But it does not need to see full code implementations.

### 12. Context Check (Pre-External Review)

Run:
```bash
uv run --no-project {plugin_root}/scripts/checks/check-context-decision.py \
  --planning-dir "<planning_dir>" \
  --upcoming-operation "External LLM Review"
```

Read `{plugin_root}/references/context-check.md` for handling the output.

- If user chooses "Continue", proceed to step 13
- If user chooses "New session + re-run", stop. File-based recovery resumes here.

### 13. External LLM Review

Read `{plugin_root}/references/external-review.md` for the full protocol.

Check `review_mode` and follow the appropriate path:
- `external_llm` → Run review.py script
- `subagent` → Launch the `deep-plan-reviewer` subagent
- `skip` → Skip to step 16

### 14. Integrate External Feedback

Analyze the suggestions in `<planning_dir>/reviews/`.

Remember that you are the authority on what to integrate or not. It's OK if you decide to not integrate anything.

**Step 1:** Write `<planning_dir>/claude-integration-notes.md` documenting:
- What suggestions you're integrating and why
- What suggestions you're NOT integrating and why

**Step 2:** Update `<planning_dir>/claude-plan.md` with the integrated changes.

### 15. User Review of Integrated Plan

Use the `question` tool:
```
question: |
  The plan has been updated with external feedback. You can now review and edit claude-plan.md.

  If you want help editing the plan, open a separate OpenCode session - this session
  is mid-workflow and can't assist with edits until the workflow completes.

  When you're done reviewing, select "Done reviewing" to continue.
header: "Review plan"
options:
  - label: "Done reviewing"
    description: "Continue to TDD planning"
```

Wait for user confirmation before proceeding.

### 16. Apply TDD Approach

Read `{plugin_root}/references/tdd-approach.md` for details.

Verify testing context exists in `claude-research.md`. If missing, research (existing codebase) or recommend (new project).

Create `claude-plan-tdd.md` mirroring the plan structure with test stubs for each section.

### 17. Context Check (Pre-Section Split)

Run:
```bash
uv run --no-project {plugin_root}/scripts/checks/check-context-decision.py \
  --planning-dir "<planning_dir>" \
  --upcoming-operation "Section splitting"
```

Read `{plugin_root}/references/context-check.md` for handling the output.

- If user chooses "Continue", proceed to step 18
- If user chooses "New session + re-run", stop. File-based recovery resumes here.

### 18. Create Section Index

Read `{plugin_root}/references/section-index.md` for details.

Read `claude-plan.md` and `claude-plan-tdd.md`. Identify natural section boundaries and create `<planning_dir>/sections/index.md`.

**CRITICAL:** index.md MUST start with a PROJECT_CONFIG block followed by a SECTION_MANIFEST block. See the reference for format requirements and examples.

Write `index.md` before proceeding to section file creation.

### 19. Check Section Progress

Run:
```bash
uv run --no-project {plugin_root}/scripts/checks/check-sections.py --planning-dir "<planning_dir>"
```

**Handle based on `state`:**
- `invalid_index`: Read `index_format.error`, fix `sections/index.md`, and re-run until valid.
- `complete`: All sections already written. Skip to step 21.
- `has_index` or `partial`: Continue to step 20.

Sections are written in batches of up to 7, in manifest order. Batch N holds manifest entries `(N-1)*7+1` to `N*7`. Print the batches as a checklist.

### 20. Write Section Files (Parallel Subagents)

Read `{plugin_root}/references/section-splitting.md` for the batch execution loop.

**For each batch:**
1. Run `generate-batch-prompts.py --batch-num N` → get JSON with `prompt_files` and `section_files`
2. In ONE message, call the `subagent` tool once per prompt file: agent `deep-plan-section-writer`, description `Write <section filename>`, prompt `Read {prompt_file} and execute the instructions.`
3. **Wait until every subagent in the batch has reported back.**
4. Verify the section files exist (each subagent writes its own file)
5. For any missing file, follow "Handle Missing Files" in the reference
6. Print the updated batch checklist, then repeat with the next batch number

### 21. Final Verification

Run `check-sections.py` one final time. Confirm `state` is `complete`.

### 22. Output Summary

Print generated files and next steps.

---

## Resuming After Compaction or in a New Session

**CRITICAL:** After compaction, the detailed instructions in this file may be lost. Follow these rules:

1. **Re-run setup to rebuild progress.** Run `setup-planning-session.py` again with the same `--file` and `--plugin-root`. Its `checklist` and `resume_from_step` come from the planning files, so they are always correct. If you lost `plugin_root`, read it from `{planning_dir}/deep_plan_config.json`.

2. **ALWAYS read the reference file for your current step before proceeding**
   - The checklist names the reference file for each step
   - Reference files are in `{plugin_root}/references/`
   - Load the `deep-plan` skill again if you are unsure

3. **NEVER skip steps** - follow the checklist exactly in order
   - If a step says "Run generate-batch-prompts.py", run the script
   - If a step says "use deep-plan-section-writer subagents", use subagents (don't write section files directly, except as the documented fallback)

4. **If message says "MISSING PREREQUISITE"** - a required file is missing but later files exist
   - This means a step was skipped but later steps ran anyway
   - Resume from the indicated step and **OVERWRITE any subsequent files**
   - Example: if `claude-plan-tdd.md` is missing but `sections/index.md` exists, create the TDD plan, then recreate the index (the old index was made without TDD context)

5. **Key reference files by step:**
   - Step 6-7: `research-protocol.md`
   - Step 8: `interview-protocol.md`
   - Step 11: `plan-writing.md`
   - Step 13: `external-review.md`
   - Step 16: `tdd-approach.md`
   - Step 18: `section-index.md` (CRITICAL - has required format)
   - Step 19-21: `section-splitting.md` (subagent workflow)
