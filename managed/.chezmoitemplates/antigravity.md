## Command execution

- If a project contains `mise.toml` or `mise.local.toml`, run commands that depend on mise-managed
  tools through `mise exec --` in non-interactive shells.
- Keep commands inside the terminal sandbox by default. When a command needs commit signing, SSH
  remotes, Git network commands to HTTPS remotes, `gh` commands that reach GitHub, `opsvc` (or
  `op`), `ntn`, or nested `claude`, `codex`, or `agy`, run it with `BypassSandbox: true` instead of
  retrying repeatedly inside the sandbox.
- After a sandbox or network failure, check for partial effects before retrying once with
  `BypassSandbox: true`. If approval is denied, report the denial and do not retry with broader
  permissions.
- When invoking nested `claude`, `codex`, or `agy`, run them non-interactively (`claude -p`,
  `codex exec`, `agy -p`).

## Workspace conventions

- Antigravity auto-loads `AGENTS.md` from the workspace root upward, not from subdirectories below
  it. Before editing files in a nested directory, check for an `AGENTS.md` in that directory or an
  intermediate directory beneath the workspace root and follow it.
- Ask clarifying questions in plain text instead of calling `ask_question`.
