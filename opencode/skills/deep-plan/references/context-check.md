# Context Check Protocol

Before critical operations, optionally prompt the user about context management.

## Key Insight

**File-based recovery is the real resilience mechanism, not compaction.**

- `scan_planning_files()` detects what's been created
- `infer_resume_step()` determines where to resume
- The skill is freshly loaded on re-run
- The step checklist is rebuilt from file state

Compaction keeps the session alive but may cause instruction loss. A new session (`/new`) plus re-running `/deep-plan` gives a clean slate with full instructions.

## Quick Check

The setup output (step 4) includes `context_check_enabled`. If `false`, skip context checks entirely.

## Running the Script

If context checks are enabled (or you're unsure), run:

```bash
uv run --no-project {plugin_root}/scripts/checks/check-context-decision.py \
  --planning-dir "<planning_dir>" \
  --upcoming-operation "<operation_name>"
```

## Handling Script Output

| action | What to do |
|--------|------------|
| `skip` | Prompts disabled - proceed immediately |
| `prompt` | Use the `question` tool with `prompt.message` as the question and `prompt.options` as the options. Use header `Context check`. |

### Option Handling

**If user chooses "Continue":**
- Proceed with the operation
- OpenCode compacts automatically if the context fills up
- If the agent gets confused after compaction, the user can start a new session and re-run

**If user chooses "New session + re-run":**
- Tell the user to run `/new`, then `/deep-plan <spec-file>` in the new session
- Stop the workflow in this session
- Progress is preserved - file-based recovery resumes where they left off

## Trade-offs Explained

| Option | Benefit | Trade-off |
|--------|---------|-----------|
| Continue | No interruption | May hit compaction later |
| New session + re-run | Fresh context, full instructions | Loses conversation history |

**Why we don't recommend manual compaction:**
- Same instruction-loss risk as automatic compaction
- No additional benefit over letting compaction happen naturally
- If you're going to interrupt, a new session plus re-run is cleaner

## When to Run Context Checks

- Before External LLM Review (upcoming operation: "External LLM Review")
- Before Section Split (upcoming operation: "Section splitting")

## Configuration

In `config.json` (in the skill directory):
```json
{
  "context": {
    "check_enabled": true
  }
}
```

Set `check_enabled` to `false` to skip all context prompts. The value is copied into `deep_plan_config.json` when a planning session starts, so edit that file to change it for a session that already exists.
