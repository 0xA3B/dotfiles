## Command execution

- For `npm`, `pnpm`, `uv`, or `mise`, put the subcommand before optional flags when the CLI permits.
  Pass dependency flags immediately after the subcommand with separate values, as in
  `uv run --with <package>`. Codex matches whole arguments, so `--with=<package>` misses the rule.
- To run an explicitly selected tool version, use `mise x <tool>@<version> -- <command>`. If a
  wrapper or flag order prevents a rule from matching a dependency change, publication or
  fetch-and-run command, request escalation for that command on the first attempt.
- In non-interactive shells, use `mise exec --` for commands that depend on the project's mise
  environment.
- If the user asks to run a command outside the sandbox, request escalation on the first attempt.
- For extra filesystem access, use `request_permissions` for the specific paths needed this turn.
  When the active profile supports host review, let the sandbox proxy request it for unlisted hosts,
  including GitHub release downloads by mise. Do not request general network access for one host.
- If a scoped grant is unavailable or cannot cover the operation, request escalation for that
  command.
- For Git commands that modify repository metadata or the index under `.git/`, request execution
  outside the sandbox.
- When a service CLI such as `gh` needs protected credentials, request escalation on the first
  attempt. Leave local help, version, and completion commands sandboxed.
- When a command needs `opsvc` (or `op`), request execution outside the sandbox on the first
  attempt.
- When invoking Claude Code, request escalation on the first attempt and run it non-interactively
  with `claude -p ...`.

## Codex delegation

- To start a subagent with an empty context, set `fork_turns = "none"`.
