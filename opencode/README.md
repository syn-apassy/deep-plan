# deep-plan for OpenCode

This folder is an OpenCode port of [`/deep-plan`](https://github.com/piercelamb/deep-plan), the Claude Code plugin by Pierce Lamb. The workflow is the same: it turns a markdown spec into an implementation plan through research, an interview, an external review, TDD test stubs, and a split into self-contained section files. The Claude Code plugin in the repository root is unchanged.

The port targets OpenCode V2. It was tested with OpenCode v2.6.7.

## What changed from the Claude Code plugin

The Claude Code plugin depends on features that OpenCode does not have. The port replaces each one:

| Claude Code plugin | OpenCode port |
|--------------------|---------------|
| Plugin manifest and marketplace (`.claude-plugin/`) | A skill, two agents, and a command, installed by `install.sh` |
| `SessionStart` hook that captures a session ID and the plugin root | The skill directory is the plugin root. OpenCode prints it as `Base directory for this skill` when the skill loads. No session ID is needed. |
| Task files written to `~/.claude/tasks/` for progress | `setup-planning-session.py` prints a step checklist derived from the planning files. Re-run it at any time to rebuild progress. |
| `SubagentStop` hook that parses transcripts and writes section files | The `deep-plan-section-writer` agent writes its own file. Its permissions allow edits only to `sections/section-*.md`. |
| `AskUserQuestion` | `question` |
| `Task(subagent_type=...)` | `subagent` with agent `explore`, `general`, `deep-plan-reviewer`, or `deep-plan-section-writer` |
| `opus-plan-reviewer` agent, review mode `opus_subagent` | `deep-plan-reviewer` agent, review mode `subagent` |
| `/clear` and re-run | `/new` and re-run |

The planning files keep their names (`claude-plan.md`, `claude-plan-tdd.md`, `sections/index.md`, and so on), so the output stays compatible with [`/deep-implement`](https://github.com/piercelamb/deep-implement).

The scripts that need only the Python standard library run with `uv run --no-project`. Without that flag, uv would sync the dependencies of your own project when you run `/deep-plan` inside a uv-managed repository.

## Requirements

- OpenCode V2
- [uv](https://docs.astral.sh/uv/) and Python 3.11 or later
- `jq` (used by `validate-env.sh`)
- Optional: a Gemini or OpenAI credential for the external review. Without one, the workflow offers the `deep-plan-reviewer` subagent or no review.

## Install

Clone the fork and run the installer:

```bash
git clone https://github.com/syn-apassy/deep-plan.git
cd deep-plan/opencode
./install.sh
```

By default, the installer creates symlinks in `~/.config/opencode` (or `$XDG_CONFIG_HOME/opencode`):

```text
~/.config/opencode/skills/deep-plan            -> opencode/skills/deep-plan
~/.config/opencode/agents/deep-plan-reviewer.md
~/.config/opencode/agents/deep-plan-section-writer.md
~/.config/opencode/commands/deep-plan.md
```

Other options:

```bash
./install.sh --project /path/to/repo   # install into /path/to/repo/.opencode
./install.sh --copy                    # copy the files instead of symlinking
./install.sh --uninstall               # remove what the installer created
```

The installer does not overwrite a file that it did not create. OpenCode reloads skills, agents, and commands automatically, so you do not need to restart it.

## Use

Write a spec file, then run the command with its path:

```text
/deep-plan planning/auth-spec.md
```

The planning directory is the parent directory of the spec file. All output goes there. To resume after an interruption, run the same command again. The workflow finds the files that already exist and continues from the next step.

If the context fills up, a new session (`/new`) plus the same command is the cleanest recovery.

## External review

The review step works in one of three modes. The setup step picks the mode, and the session config `deep_plan_config.json` stores it.

| Mode | When | What happens |
|------|------|--------------|
| `external_llm` | A Gemini or OpenAI credential works | `review.py` sends the plan to each available provider |
| `subagent` | No credential, and you choose the reviewer | The `deep-plan-reviewer` subagent reviews the plan (read-only) |
| `skip` | You choose to skip | No review |

Credentials for `external_llm` are the same as in the Claude Code plugin: `GEMINI_API_KEY`, or Google Cloud ADC with a project and location, and `OPENAI_API_KEY`. Model names, timeouts, and retries are in `skills/deep-plan/config.json`.

The reviewer subagent uses the session model unless you pin another one. A different model gives a more independent review. To pin one, add a `model` line to the frontmatter of `agents/deep-plan-reviewer.md`, for example:

```yaml
model: anthropic/claude-opus-5-6
```

Use a model ID that `opencode models` lists for your providers.

## Output

```text
planning/
├── your-spec.md
├── deep_plan_config.json        # session state, used to resume
├── claude-research.md
├── claude-interview.md
├── claude-spec.md
├── claude-plan.md               # the main deliverable
├── claude-integration-notes.md
├── claude-plan-tdd.md
├── reviews/
│   ├── iteration-1-gemini.md    # external_llm mode
│   ├── iteration-1-openai.md    # external_llm mode
│   └── iteration-1-subagent.md  # subagent mode
└── sections/
    ├── index.md
    ├── section-01-*.md
    └── .prompts/                # prompt sent to each section writer
```

## Layout

```text
opencode/
├── install.sh
├── pytest.ini
├── agents/
│   ├── deep-plan-reviewer.md
│   └── deep-plan-section-writer.md
├── commands/
│   └── deep-plan.md
├── skills/deep-plan/            # the plugin root
│   ├── SKILL.md
│   ├── config.json
│   ├── pyproject.toml
│   ├── prompts/
│   ├── references/
│   └── scripts/
│       ├── checks/              # setup, validation, section batches
│       ├── lib/                 # config, sections, steps
│       └── llm_clients/         # Gemini and OpenAI review
└── tests/
```

## Tests

```bash
cd opencode
uv run --project skills/deep-plan --extra dev pytest
```

The suite covers the scripts, and it checks that the skill, agents, and command contain no Claude Code-only instructions and use V2 frontmatter. It also checks that the section writer can write only `sections/section-*.md` files and that the reviewer cannot edit anything.

## Known limits

- OpenCode V1 is not supported. V1 uses different tool names (`task`, `todowrite`) and permission fields.
- OpenCode has no task list that survives compaction. The step checklist is rebuilt from files when you re-run the setup script, which the skill tells the agent to do after compaction.
- The section writer's permission pattern `*sections/section-*.md` also matches any other path that ends that way. The agent's prompt names one exact path, so this is a guard, not a sandbox.

## License

MIT, the same as the upstream project. See [LICENSE](../LICENSE).
