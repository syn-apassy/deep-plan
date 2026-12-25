"""Tests for the OpenCode plugin entry point (plugin/server.js).

The plugin lets `opencode plugin add` install deep-plan without install.sh.
These tests import the plugin with Node and call setup() with a fake plugin
context that records what the plugin registers.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

OPENCODE_ROOT = Path(__file__).resolve().parent.parent
PLUGIN = OPENCODE_ROOT / "plugin" / "server.js"

HARNESS = r"""
const pluginPath = process.argv[1];
const mod = await import(pluginPath);
const plugin = mod.default;
const out = { id: plugin.id, skills: [], agents: {}, commands: [], prompts: [] };

function agentEditor(existing) {
  return {
    list: () => Object.values(existing),
    get: (id) => existing[id],
    default: () => {},
    remove: () => {},
    update: (id, fn) => {
      const agent = existing[id] ?? { id, name: id, request: {}, mode: "primary", hidden: false, permissions: [{ action: "*", resource: "*", effect: "allow" }] };
      fn(agent);
      existing[id] = agent;
    },
  };
}

const agents = {};
const ctx = {
  options: {},
  location: { directory: "/tmp" },
  skill: {
    transform: async (cb) => {
      const skills = JSON.parse(process.argv[2] ?? "[]");
      cb({
        list: () => skills,
        get: (id) => skills.find((s) => s.id === id),
        add: (s) => { skills.push(s); out.skills.push(s); },
        update: () => {},
        remove: () => {},
      });
      return { dispose: async () => {} };
    },
  },
  agent: { transform: async (cb) => { cb(agentEditor(agents)); return { dispose: async () => {} }; } },
  command: {
    transform: async (cb) => {
      cb({ add: (c) => out.commands.push(c) });
      return { dispose: async () => {} };
    },
  },
  session: { prompt: async (input) => { out.prompts.push(input); } },
  permission: { hook: async (name, fn) => { out.hookName = name; hooks.push(fn); } },
};
const hooks = [];

await plugin.setup(ctx);
out.agents = agents;
for (const c of out.commands) {
  await c.execute({ sessionID: "ses_test", prompt: { text: "planning/spec.md" }, delivery: "queue" });
}
out.commands = out.commands.map((c) => ({ name: c.name, description: c.description }));
const cases = JSON.parse(process.argv[3] ?? "[]");
out.decisions = [];
for (const c of cases) {
  const event = { sessionID: "ses_test", agent: c.agent, action: c.action, resources: c.resources, effect: c.effect };
  for (const fn of hooks) await fn(event);
  out.decisions.push(event.effect);
}
console.log(JSON.stringify(out));
"""


def run_plugin(existing_skills=None, cases=None) -> dict:
    result = subprocess.run(
        ["node", "--input-type=module", "-e", HARNESS, str(PLUGIN),
         json.dumps(existing_skills or []), json.dumps(cases or [])],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


class TestPackage:
    def test_package_json_points_at_plugin(self):
        pkg = json.loads((OPENCODE_ROOT / "package.json").read_text())
        assert pkg["type"] == "module"
        assert pkg["exports"]["."] == "./plugin/server.js"
        for needed in ["plugin", "skills", "agents", "commands"]:
            assert needed in pkg["files"], needed
        assert "tests" not in pkg["files"]
        # define() is an identity function, so the plugin needs no dependencies.
        assert not pkg.get("dependencies")


class TestPluginSetup:
    def test_plugin_id(self):
        assert run_plugin()["id"] == "deep-plan"

    def test_registers_skill_with_absolute_path_and_body(self):
        out = run_plugin()
        assert len(out["skills"]) == 1
        skill = out["skills"][0]
        assert skill["id"] == "deep-plan"
        assert skill["path"] == str(OPENCODE_ROOT / "skills" / "deep-plan" / "SKILL.md")
        assert skill["description"].startswith("Creates detailed")
        assert skill["content"].lstrip().startswith("# Deep Planning Skill")
        assert "---" not in skill["content"].split("\n", 1)[0]

    def test_does_not_override_a_skill_installed_from_files(self):
        existing = [{"id": "deep-plan", "name": "deep-plan", "path": "/x/SKILL.md", "content": "x"}]
        assert run_plugin(existing)["skills"] == []

    def test_registers_both_agents_from_markdown(self):
        agents = run_plugin()["agents"]
        assert set(agents) == {"deep-plan-reviewer", "deep-plan-section-writer"}
        writer = agents["deep-plan-section-writer"]
        assert writer["mode"] == "subagent"
        assert writer["system"].startswith("You are a section-writer agent")
        assert writer["description"].startswith("Writes one self-contained")
        # Agent rules are appended after the defaults, so they win.
        assert writer["permissions"][-1] == {
            "action": "edit", "resource": "*sections/section-*.md", "effect": "allow",
        }
        assert {"action": "*", "resource": "*", "effect": "deny"} in writer["permissions"]
        reviewer = agents["deep-plan-reviewer"]
        assert not any(p["action"] == "edit" and p["effect"] == "allow" for p in reviewer["permissions"])

    def test_registers_command_that_prompts_with_arguments(self):
        out = run_plugin()
        assert out["commands"] == [{
            "name": "deep-plan",
            "description": "Turn a markdown spec into a researched, reviewed, TDD-oriented plan split into section files",
        }]
        assert len(out["prompts"]) == 1
        prompt = out["prompts"][0]
        assert prompt["sessionID"] == "ses_test"
        assert prompt["delivery"] == "queue"
        assert "Load the `deep-plan` skill" in prompt["text"]
        assert "Spec file argument: planning/spec.md" in prompt["text"]
        assert "$ARGUMENTS" not in prompt["text"]


class TestPermissionHook:
    """Plugin-registered agents get global rules appended after their own rules,
    so the plugin re-applies the agent's rules in an evaluate hook (tighten only)."""

    def decide(self, *cases):
        keys = ("agent", "action", "resources", "effect")
        out = run_plugin(cases=[dict(zip(keys, c)) for c in cases])
        assert out["hookName"] == "evaluate"
        return out["decisions"]

    def test_section_writer_shell_denied_even_if_global_allows(self):
        assert self.decide(("deep-plan-section-writer", "shell", ["ls"], "allow")) == ["deny"]

    def test_section_writer_can_write_section_file(self):
        assert self.decide(
            ("deep-plan-section-writer", "edit", ["planning/sections/section-01-a.md"], "allow"),
        ) == ["allow"]

    def test_section_writer_other_edit_denied(self):
        assert self.decide(
            ("deep-plan-section-writer", "edit", ["src/app.py"], "allow"),
            ("deep-plan-section-writer", "edit", ["planning/sections/section-01-a.md", "src/app.py"], "allow"),
        ) == ["deny", "deny"]

    def test_reviewer_cannot_edit_or_shell(self):
        assert self.decide(
            ("deep-plan-reviewer", "edit", ["planning/claude-plan.md"], "allow"),
            ("deep-plan-reviewer", "shell", ["rm -rf x"], "ask"),
            ("deep-plan-reviewer", "read", ["planning/claude-plan.md"], "allow"),
        ) == ["deny", "deny", "allow"]

    def test_hook_never_loosens(self):
        assert self.decide(("deep-plan-reviewer", "read", ["/etc/x"], "ask")) == ["ask"]

    def test_other_agents_untouched(self):
        assert self.decide(
            ("build", "shell", ["ls"], "allow"),
            (None, "edit", ["src/app.py"], "allow"),
        ) == ["allow", "allow"]
