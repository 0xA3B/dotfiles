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
- For extra filesystem access, use `request_permissions` for the specific paths needed this turn.
  For network access, let the sandbox proxy request review of unlisted hosts, including GitHub
  release downloads by mise. Do not request general network access through `request_permissions` for
  one host.
- If a scoped grant is unavailable or cannot cover the operation, request escalation for that
  command.
- For Git commands that modify repository metadata or the index under `.git/`, request execution
  outside the sandbox.
- When a service CLI such as `gh` needs protected credentials, request escalation on the first
  attempt. Leave local help, version, and completion commands sandboxed.
- When a command needs `opsvc` (or `op`), request execution outside the sandbox on the first
  attempt.
- When invoking Claude Code, request escalation on the first attempt and run it non-interactively
  with `claude -p ...`. Claude Code needs read and write access to `~/.claude/`, and nested
  sandboxing is unreliable in this environment.
- After a sandbox or network failure, check for partial effects before retrying once with the needed
  permission. If review denies access, report the denial and do not retry with broader permissions.

## Codex delegation

- Set `fork_turns = "none"` by default and make the subagent task self-contained. Use a positive,
  bounded turn count when the subtask needs recent conversation context. Use `fork_turns = "all"`
  only when the subtask materially depends on the complete parent conversation.
