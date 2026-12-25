# Parallel Section File Writing

Write section files using parallel subagents. By this point you have:
- A valid `sections/index.md` with a SECTION_MANIFEST block
- The section progress from step 19 (`check-sections.py`)

**How it works:** Each `deep-plan-section-writer` subagent reads its prompt file, writes its own section file with the `write` tool, and replies `WROTE <path>`. The agent can only write files that match `sections/section-*.md`. You launch the subagents and then verify that the files exist.

## Batch Structure

Sections are grouped into batches of up to 7, in manifest order:
- Batch 1: manifest entries 1-7
- Batch 2: manifest entries 8-14
- and so on

All sections in a batch run in parallel. Batch N+1 starts only after batch N is verified.

```
batch-1
 ├─► section-01-setup ─┐
 ├─► section-02-core  ─┼─► (all parallel)
 └─► section-03-api   ─┘

batch-2 (after batch-1 is verified)
 ├─► section-08-tests ─┐
 └─► section-09-docs  ─┴─► (all parallel)

final verification (after the last batch)
output summary
```

Print the batches as a checklist before you start, and print it again after each batch.

## Batch Execution Loop

For each batch:

### 1. Run generate-batch-prompts.py

```bash
uv run --no-project {plugin_root}/scripts/checks/generate-batch-prompts.py \
  --planning-dir "<planning_dir>" \
  --batch-num N
```

The script outputs JSON:
- `prompt_files`: paths to the prompt files for the sections in this batch that are still missing
- `section_files`: the matching section file paths that the subagents must write
- `total_batches`: the number of batches
- `message`: present when there is nothing to do for this batch

If `prompt_files` is empty, the batch is already done. Go to the next batch.

### 2. Launch Parallel Subagents

**IMPORTANT:** Launch ALL subagent calls for the batch in a single message.

For each prompt file path in the `prompt_files` array, call the `subagent` tool:
- `agent`: `deep-plan-section-writer`
- `description`: `Write {section_filename}` (from the prompt file name)
- `prompt`: `Read {prompt_file_path} and execute the instructions.`

Example: If the JSON output has 5 prompt files, send a single message with 5 subagent calls.

### 3. Wait for Every Subagent

Subagents run in the background. Each one sends a result message when it goes idle. Keep a list of the session IDs that you launched and wait until each one has reported. Do not start the next batch and do not end your turn with a final summary while subagents are still running.

### 4. Verify Files Were Written

After all subagents in the batch report, check which files exist:

```bash
uv run --no-project {plugin_root}/scripts/checks/check-sections.py --planning-dir "<planning_dir>"
```

Compare `missing_sections` against the sections in this batch.

### 5. Handle Missing Files

If any section in this batch is still missing:

**Step 1: Retry the subagent**
Re-run `generate-batch-prompts.py --batch-num N`. It generates prompts only for the missing sections. Launch the subagents again.

**Step 2: Manual fallback**
If a file is still missing after the retry:
1. If the subagent replied with the full section markdown, write it to `{planning_dir}/sections/{filename}` with the `write` tool.
2. Otherwise, read the prompt file and write the section yourself.

### 6. Next Batch

If there are more batches, repeat from step 1 with the next batch number.

## Final Verification

After all batches complete, run check-sections.py to confirm `state == "complete"`:

```bash
uv run --no-project {plugin_root}/scripts/checks/check-sections.py --planning-dir "<planning_dir>"
```

## Section File Requirements

Each section file must be **completely self-contained**. The implementer should be able to read only that section file, create a task list, and start implementing immediately without referencing any other documents.

## Debugging

If sections aren't being written:

1. **Check sections dir:** `ls {planning_dir}/sections/` - see what was written
2. **Check prompt files:** `{planning_dir}/sections/.prompts/` - review what was sent to each subagent
3. **Check the subagent reply:** A reply without `WROTE` usually means the write was denied. Make sure that the `deep-plan-section-writer` agent file is installed and that no project permission rule denies `edit` on `sections/section-*.md`.
4. **Check the agent is installed:** the file `deep-plan-section-writer.md` must be in `~/.config/opencode/agents/` or `.opencode/agents/`.

## Prompt Files

The script writes full prompt files to `<planning_dir>/sections/.prompts/`. These persist (not temporary) and can be reviewed for debugging if a subagent produces unexpected output.
