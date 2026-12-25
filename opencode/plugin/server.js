// OpenCode V2 server plugin for deep-plan.
//
// Install with:
//   opencode plugin add 'github:syn-apassy/deep-plan#main::path:opencode'
//
// The plugin registers the same three things that install.sh links into
// ~/.config/opencode: the deep-plan skill, the two subagents, and the
// /deep-plan command. The Markdown files in this package stay the single
// source of truth. The plugin reads them at load time.
//
// It has no dependencies. Plugin.define() from @opencode/plugin is an
// identity function, so a plain { id, setup } object is a valid plugin.

import { readFileSync, readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const SKILL_ID = "deep-plan";
const SKILL_FILE = join(ROOT, "skills", SKILL_ID, "SKILL.md");
const AGENTS_DIR = join(ROOT, "agents");
const COMMAND_FILE = join(ROOT, "commands", "deep-plan.md");

const unquote = (value) => value.trim().replace(/^"(.*)"$/, "$1").replace(/^'(.*)'$/, "$1");

/**
 * Parse the small frontmatter subset that this package uses: scalar
 * `key: value` lines and a `permissions:` list of action/resource/effect maps.
 */
export function parseMarkdown(text) {
  const match = /^---\r?\n([\s\S]*?)\r?\n---\r?\n?([\s\S]*)$/.exec(text);
  if (!match) return { data: {}, body: text };
  const [, raw, body] = match;
  const data = {};
  let permissions = null;
  let current = null;
  for (const line of raw.split(/\r?\n/)) {
    if (!line.trim()) continue;
    if (/^permissions:\s*$/.test(line)) {
      permissions = [];
      data.permissions = permissions;
      continue;
    }
    if (permissions && /^\s+/.test(line)) {
      let item = line.trim();
      if (item.startsWith("- ")) {
        current = {};
        permissions.push(current);
        item = item.slice(2);
      }
      const idx = item.indexOf(":");
      if (current && idx > 0) current[item.slice(0, idx).trim()] = unquote(item.slice(idx + 1));
      continue;
    }
    permissions = null;
    const idx = line.indexOf(":");
    if (idx > 0) data[line.slice(0, idx).trim()] = unquote(line.slice(idx + 1));
  }
  return { data, body: body.trim() };
}

const read = (file) => parseMarkdown(readFileSync(file, "utf8"));

// OpenCode permission wildcards: whole-value match, `*` = any characters
// (including `/`), `?` = one character.
const wildcard = (pattern) =>
  new RegExp(
    "^" +
      pattern
        .split("")
        .map((ch) => (ch === "*" ? ".*" : ch === "?" ? "." : ch.replace(/[.+^${}()|[\]\\]/g, "\\$&")))
        .join("") +
      "$",
    "s",
  );

/** Last matching rule wins. Returns undefined when no rule matches. */
export function evaluate(rules, action, resource) {
  let effect;
  for (const rule of rules) {
    if (wildcard(rule.action).test(action) && wildcard(rule.resource).test(resource)) effect = rule.effect;
  }
  return effect;
}

export default {
  id: "deep-plan",
  async setup(ctx) {
    const skill = read(SKILL_FILE);
    await ctx.skill.transform((editor) => {
      // A copy installed from files (install.sh) wins over the plugin copy.
      if (editor.get(SKILL_ID)) return;
      editor.add({
        id: SKILL_ID,
        name: skill.data.name || SKILL_ID,
        description: skill.data.description,
        path: SKILL_FILE,
        content: skill.body,
      });
    });

    const agents = readdirSync(AGENTS_DIR)
      .filter((name) => name.endsWith(".md"))
      .map((name) => ({ id: name.slice(0, -3), ...read(join(AGENTS_DIR, name)) }));
    await ctx.agent.transform((editor) => {
      for (const { id, data, body } of agents) {
        editor.update(id, (agent) => {
          agent.description = data.description;
          agent.mode = data.mode || "subagent";
          agent.system = body;
          if (data.model) agent.model = data.model;
          // Append so these rules come after the defaults. The last match wins.
          agent.permissions = [...(agent.permissions ?? []), ...(data.permissions ?? [])];
        });
      }
    });

    // For plugin-registered agents, OpenCode appends the user's global rules
    // after the agent's own rules, so a global `shell * allow` would beat the
    // agent's `* * deny`. Re-apply each agent's own rules here. This only
    // tightens a decision. It never turns ask or deny into allow.
    const ownRules = new Map(agents.map((a) => [a.id, a.data.permissions ?? []]));
    if (typeof ctx.permission?.hook === "function") {
      await ctx.permission.hook("evaluate", async (event) => {
        const rules = ownRules.get(event.agent);
        if (!rules || event.effect === "deny") return;
        const resources = event.resources?.length ? event.resources : ["*"];
        if (resources.some((resource) => evaluate(rules, event.action, resource) === "deny")) {
          event.effect = "deny";
          event.message = `${event.agent} is not allowed to use ${event.action} on ${resources.join(", ")}`;
        }
      });
    }

    const command = read(COMMAND_FILE);
    await ctx.command.transform((editor) => {
      editor.add({
        name: "deep-plan",
        description: command.data.description,
        execute: async ({ sessionID, prompt, delivery }) => {
          const args = (prompt?.text ?? "").trim();
          await ctx.session.prompt({
            ...prompt,
            sessionID,
            text: command.body.split("$ARGUMENTS").join(args),
            delivery,
          });
        },
      });
    });
  },
};
