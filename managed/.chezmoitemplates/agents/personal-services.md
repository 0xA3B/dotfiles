## GitHub

- Treat repositories under `~/Code/personal/`, the dotfiles repository, and remotes owned by `0xA3B`
  as personal scope. If path and remote disagree, verify ownership before writes.
- Use the `0xA3B` account for GitHub operations. Use each repository's configured remote URL as-is,
  and change the active `gh` account only when the user asks.

## Notion

- Prefer Notion MCP for page and database work. Use `ntn` for scripts, structured API requests, and
  capabilities missing from MCP.
- Before Notion writes, verify the workspace ID and destination page or database, not the workspace
  display name alone.
- Use `ntn whoami` or `ntn doctor` for authentication checks. Keep token-printing commands such as
  `ntn auth token` out of diagnostics.

## Personal project credentials

- For authorized personal tasks and automation, use `opsvc run -- <command>` with 1Password
  references such as `op://Automation/...` in the environment. Only the `Automation` vault is
  approved for service account use. If the account or vault differs, stop and report the mismatch
  without exposing secrets.
- Use plain `op` only when the user explicitly names it and the target vault or item.
