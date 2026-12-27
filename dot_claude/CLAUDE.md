@~/.agents/AGENTS.md

## Claude Code

- Native Opus seats: `subagent_type: "opus"` with `effort` set per role. Don't pass `model`; it replaces the pinned model.
- Workflows run Claude workers only. Use them to coordinate several Opus seats, passing `{model: "claude-opus-5-6", effort: "high"}` to each worker; reach Codex, Antigravity, and Grok from the main thread through T3.
- If a built-in, plugin, or helper agent would run on Sonnet or Haiku, set its model explicitly or don't use it.
