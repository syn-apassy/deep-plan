# deep-plan for OpenCode

This folder is an OpenCode port of [`/deep-plan`](https://github.com/piercelamb/deep-plan), the Claude Code plugin by Pierce Lamb. The workflow is the same: it turns a markdown spec into an implementation plan through research, an interview, an external review, TDD test stubs, and a split into self-contained section files. The Claude Code plugin in the repository root is unchanged.

The port targets OpenCode V2. It was tested with OpenCode v2.6.7.

## What changed from the Claude Code plugin

The Claude Code plugin depends on features that OpenCode does not have. The port replaces each one:

| Claude Code plugin | OpenCode port |
|--------------------|---------------|
| Plugin manifest and marketplace (`.claude-plugin/`) | An OpenCode plugin package (`package.json` and `plugin/server.js`) for `opencode plugin add`, or `install.sh` |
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

You can install the port in two ways. Use one of them, not both.

### Option A: OpenCode plugin (recommended)

Run:

```bash
opencode plugin add 'github:syn-apassy/deep-plan#main::path:opencode'
```

OpenCode downloads the `opencode/` folder of the fork, adds it to `plugins` in your global `opencode.json`, and loads it. Because the specifier follows the `main` branch, OpenCode checks for updates at startup and every 24 hours. To remove it, run:

```bash
opencode plugin remove 'github:syn-apassy/deep-plan#main::path:opencode'
```

The plugin (`plugin/server.js`) has no dependencies. When it loads, it reads the Markdown files in this folder and registers:

- the `deep-plan` skill
- the `deep-plan-reviewer` and `deep-plan-section-writer` subagents
- the `/deep-plan` command

If a `deep-plan` skill is already installed from files, the plugin does not replace it.

OpenCode puts your global permission rules after the rules of an agent that a plugin registers. A global rule such as `shell * allow` would then beat the agent's own `* * deny`. To keep the agents restricted, the plugin also adds a permission `evaluate` hook. The hook checks each request from the two deep-plan agents against the agent's own rules and denies it if those rules deny it. The hook only tightens a decision. It never turns `ask` or `deny` into `allow`.

To load the plugin from a local clone instead, add the folder path to `plugins` in an `opencode.json`:

```jsonc
{
  "$schema": "https://opencode.ai/config.json",
  "plugins": ["/path/to/deep-plan/opencode"]
}
```

### Option B: install.sh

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

The reviewer subagent uses the session model unless you pin another one. A different model gives a more independent review. To pin one with either install option, set it in your `opencode.json`:

```jsonc
{
  "agents": {
    "deep-plan-reviewer": { "model": "anthropic/claude-opus-5-6" }
  }
}
```

With `install.sh`, you can instead add a `model:` line to the frontmatter of `agents/deep-plan-reviewer.md`. Use a model ID that `opencode models` lists for your providers.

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
├── package.json                 # plugin package for `opencode plugin add`
├── plugin/
│   └── server.js                # registers the skill, agents, and command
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

The suite covers the scripts and the plugin entry point (the plugin tests need Node). It also checks that the skill, agents, and command contain no Claude Code-only instructions and use V2 frontmatter. It also checks that the section writer can write only `sections/section-*.md` files and that the reviewer cannot edit anything.

## Known limits

- OpenCode V1 is not supported. V1 uses different tool names (`task`, `todowrite`) and permission fields.
- OpenCode has no task list that survives compaction. The step checklist is rebuilt from files when you re-run the setup script, which the skill tells the agent to do after compaction.
- The section writer's permission pattern `*sections/section-*.md` also matches any other path that ends that way. The agent's prompt names one exact path, so this is a guard, not a sandbox.

## License

MIT, the same as the upstream project. See [LICENSE](../LICENSE).
