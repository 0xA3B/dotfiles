## Command execution

- For `npm`, `pnpm`, `uv`, or `mise`, put the subcommand before optional flags when the CLI permits.
  Pass dependency flags immediately after the subcommand with separate values, as in
  `uv run --with <package>`. Codex matches whole arguments, so `--with=<package>` misses the rule.
- To run an explicitly selected tool version, use `mise x <tool>@<version> -- <command>`. If a
  wrapper or flag order prevents a rule from matching a dependency change, publication or
  fetch-and-run command, request escalation for that command on the first attempt.
- If a project contains `mise.toml` or `mise.local.toml`, run commands that depend on mise-managed
  tools with `mise exec --` in non-interactive shells.
- If the user asks to run a command outside the sandbox, request escalation on the first attempt.
- If an unexpected command fails because of sandboxing or blocked network access, retry it once with
  escalation.
- For Git commands that modify repository metadata or the index under `.git/`, request execution
  outside the sandbox.
- For service CLIs such as `gh`, when commands require network or protected credential access,
  request escalation on the first attempt. Local help, version, and completion generation do not
  inherently need it.
- The sandbox allows `github.com` and `api.github.com` so mise can resolve releases. Requests to
  those hosts alone do not trigger auto-review. Keep other service APIs such as Notion off the
  allowlist and request task-scoped approval for access.
- When a command needs `opsvc` (or `op`), request execution outside the sandbox on the first
  attempt.
- When invoking Claude Code, request escalation on the first attempt and run it non-interactively
  with `claude -p ...`. Claude Code needs read and write access to `~/.claude/`, and nested
  sandboxing is unreliable in this environment.

## Codex delegation

- Set `fork_turns = "none"` by default and make the subagent task self-contained. Use a positive,
  bounded turn count when the subtask needs recent conversation context. Use `fork_turns = "all"`
  only when the subtask materially depends on the complete parent conversation.
