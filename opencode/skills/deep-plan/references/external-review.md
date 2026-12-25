# External Review Protocol

This step sends `claude-plan.md` for independent review. The review mode determines how the review is performed.

## Review Modes

Use `review_mode` from the setup output (also in `deep_plan_config.json`).

| Mode | When Used | Action |
|------|-----------|--------|
| `external_llm` | External LLMs configured (default) | Run review.py |
| `subagent` | No external LLMs, user chose the reviewer subagent | Launch `deep-plan-reviewer` |
| `skip` | User chose to skip review | Skip to step 16 |

---

## Mode: external_llm (Default)

Run unified review script:
```bash
uv run --directory {plugin_root} scripts/llm_clients/review.py --planning-dir "{planning_dir}"
```

The script automatically:
- Detects which LLMs are available (Gemini, OpenAI, or both)
- Runs available reviewers in parallel (if both) or single-threaded (if one)
- Writes results to `{planning_dir}/reviews/`

The first run installs the Python dependencies (`google-genai`, `openai`) into a uv environment in the skill directory. Use a shell timeout of at least 300000 ms.

### Output Format

The script returns JSON:
```json
{
  "reviews": {
    "gemini": {"success": true, "provider": "gemini", "model": "...", "analysis": "..."},
    "openai": {"success": true, "provider": "openai", "model": "...", "analysis": "..."}
  },
  "files_written": ["reviews/iteration-1-gemini.md", "reviews/iteration-1-openai.md"],
  "gemini_available": true,
  "openai_available": true
}
```

### Handling Failures

- If one LLM fails, the other still runs
- Script exits 0 if at least one review succeeds, 1 if all fail

---

## Mode: subagent

Print status:
```
═══════════════════════════════════════════════════════════════
STEP 13/22: SUBAGENT PLAN REVIEW
═══════════════════════════════════════════════════════════════
Launching deep-plan-reviewer subagent for plan review...
```

**Steps:**

1. Launch the subagent with the `subagent` tool (pass the file path, not the content):
```
agent: deep-plan-reviewer
description: Review implementation plan
prompt: Review the implementation plan at: {planning_dir}/claude-plan.md
```

2. Wait for the subagent's result message. The review is the subagent's final reply.

3. Write the review to `{planning_dir}/reviews/iteration-1-subagent.md` (the `write` tool creates the `reviews/` directory):
```markdown
# Subagent Review

**Agent:** deep-plan-reviewer
**Generated:** {ISO timestamp}

---

{subagent_output}
```

4. Proceed to step 14 (integrate feedback)

The reviewer uses the model set in its agent file, or the session model if none is set. A reviewer on a different model than the planner gives a more independent review. See the README for how to pin one.

---

## Mode: skip

Print status:
```
═══════════════════════════════════════════════════════════════
STEP 13/22: EXTERNAL REVIEW - SKIPPED
═══════════════════════════════════════════════════════════════
External review skipped per user choice.
Proceeding to TDD planning.
───────────────────────────────────────────────────────────────
```

Skip directly to step 16 (TDD approach). Steps 14-15 are not applicable.

---

## Output Location

All modes write to `{planning_dir}/reviews/`:
- `iteration-1-gemini.md` - Gemini review (external_llm mode)
- `iteration-1-openai.md` - OpenAI review (external_llm mode)
- `iteration-1-subagent.md` - Reviewer subagent output (subagent mode)
