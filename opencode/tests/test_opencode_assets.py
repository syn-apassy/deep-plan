"""Tests for the OpenCode-specific assets: skill, agents, command, and prompts.

These guard against Claude Code leftovers (hooks, Task tool, AskUserQuestion,
~/.claude paths) and make sure the OpenCode frontmatter uses V2 fields.
"""

import re
from pathlib import Path

import pytest

OPENCODE_ROOT = Path(__file__).resolve().parent.parent
SKILL_ROOT = OPENCODE_ROOT / "skills" / "deep-plan"
AGENTS_DIR = OPENCODE_ROOT / "agents"
COMMANDS_DIR = OPENCODE_ROOT / "commands"

# Claude Code-only concepts that must not appear in OpenCode instructions.
CLAUDE_ONLY = [
    "AskUserQuestion",
    "TaskUpdate",
    "TaskList",
    "TaskCreate",
    "subagent_type",
    "SubagentStop",
    "SessionStart",
    "DEEP_SESSION_ID",
    "CLAUDE_PLUGIN_ROOT",
    "~/.claude",
    "/clear",
    "web-search-researcher",
    "Task(",
]


def parse_frontmatter(path: Path) -> tuple[dict, str]:
    """Parse a small YAML frontmatter block without a YAML dependency.

    Supports scalar `key: value` lines and a `permissions:` list of
    `- action/resource/effect` mappings, which is all these files use.
    """
    text = path.read_text()
    match = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.DOTALL)
    assert match, f"{path} has no frontmatter"
    raw, body = match.groups()
    data: dict = {}
    permissions: list[dict] = []
    current: dict | None = None
    in_permissions = False
    for line in raw.split("\n"):
        if not line.strip():
            continue
        if line.startswith("permissions:"):
            in_permissions = True
            continue
        if in_permissions and line.startswith("  "):
            item = line.strip()
            if item.startswith("- "):
                current = {}
                permissions.append(current)
                item = item[2:]
            key, _, value = item.partition(":")
            assert current is not None
            current[key.strip()] = value.strip().strip('"')
            continue
        in_permissions = False
        key, _, value = line.partition(":")
        data[key.strip()] = value.strip().strip('"')
    if permissions:
        data["permissions"] = permissions
    return data, body


def all_instruction_files() -> list[Path]:
    files = [SKILL_ROOT / "SKILL.md"]
    files += sorted((SKILL_ROOT / "references").glob("*.md"))
    files += sorted(AGENTS_DIR.glob("*.md"))
    files += sorted(COMMANDS_DIR.glob("*.md"))
    files.append(SKILL_ROOT / "prompts" / "section_writer" / "prompt.md")
    return files


class TestNoClaudeLeftovers:
    @pytest.mark.parametrize("path", all_instruction_files(), ids=lambda p: p.name)
    def test_no_claude_only_concepts(self, path):
        text = path.read_text()
        found = [term for term in CLAUDE_ONLY if term in text]
        assert not found, f"{path.name} still mentions Claude Code-only terms: {found}"

    def test_no_hooks_directory(self):
        assert not (OPENCODE_ROOT / "hooks").exists()
        assert not (SKILL_ROOT / "scripts" / "hooks").exists()


class TestSkill:
    def test_skill_frontmatter(self):
        data, body = parse_frontmatter(SKILL_ROOT / "SKILL.md")
        assert data["name"] == "deep-plan"
        assert data["description"]
        assert "question" in body
        assert "subagent" in body

    def test_skill_uses_base_directory_as_plugin_root(self):
        body = (SKILL_ROOT / "SKILL.md").read_text()
        assert "Base directory for this skill" in body

    def test_referenced_files_exist(self):
        body = (SKILL_ROOT / "SKILL.md").read_text()
        for ref in set(re.findall(r"references/([a-z-]+\.md)", body)):
            assert (SKILL_ROOT / "references" / ref).exists(), ref
        for script in set(re.findall(r"scripts/(?:checks|llm_clients)/[a-z_-]+\.(?:py|sh)", body)):
            assert (SKILL_ROOT / script).exists(), script

    def test_runtime_files_live_in_skill_dir(self):
        for name in ["config.json", "pyproject.toml"]:
            assert (SKILL_ROOT / name).exists(), name


class TestAgents:
    def test_expected_agents_exist(self):
        names = sorted(p.stem for p in AGENTS_DIR.glob("*.md"))
        assert names == ["deep-plan-reviewer", "deep-plan-section-writer"]

    @pytest.mark.parametrize("name", ["deep-plan-reviewer", "deep-plan-section-writer"])
    def test_agents_are_v2_subagents(self, name):
        data, body = parse_frontmatter(AGENTS_DIR / f"{name}.md")
        assert data["mode"] == "subagent"
        assert data["description"]
        assert body.strip()
        # V1 fields are deprecated in V2.
        for legacy in ["tools", "permission", "temperature", "prompt", "maxSteps"]:
            assert legacy not in data, f"{name} uses legacy field {legacy}"

    @staticmethod
    def effect(perms: list[dict], action: str, resource: str) -> str:
        """Resolve a permission the way OpenCode does: last matching rule wins."""
        result = "ask"
        for rule in perms:
            pattern = "^" + re.escape(rule["resource"]).replace(r"\*", ".*").replace(r"\?", ".") + "$"
            action_pattern = "^" + re.escape(rule["action"]).replace(r"\*", ".*") + "$"
            if re.match(action_pattern, action) and re.match(pattern, resource):
                result = rule["effect"]
        return result

    def test_reviewer_is_read_only(self):
        data, _ = parse_frontmatter(AGENTS_DIR / "deep-plan-reviewer.md")
        perms = data["permissions"]
        assert self.effect(perms, "read", "planning/claude-plan.md") == "allow"
        assert self.effect(perms, "edit", "planning/claude-plan.md") == "deny"
        assert self.effect(perms, "shell", "rm -rf /") == "deny"
        assert self.effect(perms, "subagent", "general") == "deny"

    def test_section_writer_can_only_write_section_files(self):
        data, _ = parse_frontmatter(AGENTS_DIR / "deep-plan-section-writer.md")
        perms = data["permissions"]
        assert self.effect(perms, "read", "planning/claude-plan.md") == "allow"
        assert self.effect(perms, "edit", "planning/sections/section-01-setup.md") == "allow"
        assert self.effect(perms, "edit", "sections/section-01-setup.md") == "allow"
        assert self.effect(perms, "edit", "/abs/planning/sections/section-02-api.md") == "allow"
        assert self.effect(perms, "edit", "planning/sections/index.md") == "deny"
        assert self.effect(perms, "edit", "planning/claude-plan.md") == "deny"
        assert self.effect(perms, "edit", "src/app.py") == "deny"
        assert self.effect(perms, "shell", "ls") == "deny"


class TestCommand:
    def test_deep_plan_command(self):
        path = COMMANDS_DIR / "deep-plan.md"
        data, body = parse_frontmatter(path)
        assert data["description"]
        assert "$ARGUMENTS" in body
        assert "deep-plan" in body
        assert "template" not in data


class TestSectionWriterPrompt:
    def test_prompt_tells_agent_to_write_file(self):
        text = (SKILL_ROOT / "prompts" / "section_writer" / "prompt.md").read_text()
        assert "{PLANNING_DIR}/sections/{SECTION_FILENAME}" in text
        assert "write" in text.lower()
        assert "hook" not in text.lower()
