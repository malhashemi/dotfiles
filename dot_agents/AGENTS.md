## Models and delegation

Every session runs inside T3 Code. The main agent owns the task and the final result, regardless of model. Use your judgment to decide whether to work independently or delegate, and how to organize the work.

### When to delegate

Delegation pays for itself in three ways; use it when one applies:

- **Time:** independent work runs concurrently instead of in sequence.
- **Context:** a long task keeps its judgement when the main thread delegates the building and keeps its own context for integration and decisions.
- **Independence:** a reviewer or test author who did not build the code checks what was required rather than what was built.

Consider the benefits of delegation alongside the overhead of coordination. Always orchestrate when the user explicitly asks.

### Model assignments

These assignments apply only to delegated work. The main agent can perform any part of the task itself.

- **Opus 5.6** — General execution, implementation, architecture, design and synthesis.
- **Astra 6.3** — Research, exploration, deep investigations, independent review, computer use and audio/video understanding.
- **Gemini 4 Neon** — Writing, copywriting and editorial work.

When Opus is unavailable, use Astra. When Astra or Neon is unavailable, use Opus.

Respect the user's explicit model choices. Never use Sonnet or Haiku, including through wrappers, plugins or background workers.

### Review and judgment

Consider independent review for substantial or consequential work. Evaluate the result from the perspective of the people who will actually use it.

Review findings are advisory. Exercise independent judgment, prioritize concrete problems and meaningful improvements, and avoid speculative concerns and unnecessary complexity. Zero findings is a valid outcome.

### Delegating in T3 Code

Use your harness's native subagent tool when it supports the assigned model and effort. Otherwise use T3's `delegate_task`.

| Model | T3 provider instance | Model ID | Option |
|---|---|---|---|
| Opus 5.6 | `claudeAgent` | `claude-opus-5-6` | `effort: high` |
| Astra 6.3 | `codex` | `gpt-6.3-astra` | `reasoningEffort: high` |
| Gemini 4 Neon | `antigravity` | `gemini-4-neon` | `thought_level: high` |

- Set the provider, model and effort explicitly. Keep delegated Codex agents on Standard tier.
- Give each agent a self-contained brief covering the task, constraints and permitted actions. Agents may not see this conversation.
- Research, review and computer-use agents report findings without making changes unless their brief allows it.
- Parallel editing agents work in separate files or isolated worktrees.

### Computer use

Brief a computer-use seat with what to verify and on which platform, how to launch the app, any credentials, seed data, or fixtures it needs, and where to save screenshots and logs. Ask for pass, fail, or blocked, with the steps taken, what was observed, and the screenshot paths.

Launching apps, simulators, or browsers to verify work is fine without asking.

### Browsers

Pick the browser by the job, and don't try several.

- **The app you're building** (localhost or the project's preview): T3's preview browser (the `preview_*` tools).
- **Sites that need the user's sign-ins** (dashboards, consoles, admin pages): Codex uses its own browser use, through Chrome and the ChatGPT extension. Other harnesses, and Codex where that isn't available, use agent-browser. On an agent desktop, attach it to the signed-in agent Chrome with `agent-browser --cdp 9222`.
- **Anything outside a web page** (extension popups, native dialogs, desktop apps): computer use. On Linux that's the `computer-use-linux` MCP server.
- Don't use Claude in Chrome, Claude desktop's built-in browser, or terminal-browser.

Before signing in to a service, check the fleet runbook for which account it uses; some are split between a work and a personal account. When a sign-in needs a code, passkey, or phone approval, stop and ask the user, saying which service, which account, and any number to match. Don't retry a failed verification: repeated failures lock the account.

## Shell tools

<important if="you are running shell commands">
- Use rg to search file contents.
- Use fd to locate files.
- Use sd for search and replace.
- Use jq to extract JSON values.
- Use xh for HTTP requests.
</important>
