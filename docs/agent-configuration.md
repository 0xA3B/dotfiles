# Coding agent configuration

Apply these rules when editing managed configuration for Claude Code, Codex, Antigravity, or T3
Code.

## User instructions and account scope

- Manage user instructions as whole files so updates reach existing machines. Edit
  [shared instructions](../managed/.chezmoitemplates/agents/user.md) for guidance every harness can
  follow, each harness's own template for shell, sandbox, and delegation mechanics, and
  [personal services](../managed/.chezmoitemplates/agents/personal-services.md) for personal
  accounts only. Keep repository `AGENTS.md` and `CLAUDE.md` files ignored in
  [`.chezmoiignore.tmpl`](../managed/.chezmoiignore.tmpl) and allow only the rendered
  user-instruction targets.
- Only Claude has a separate personal account on work machines (`~/.claude-personal` on work
  machines, `~/.claude` elsewhere). Gate personal Codex settings, Antigravity, and T3 Code on
  `work_machine`.
- Put a setting in [Claude core settings](../managed/.chezmoitemplates/claude/settings/core.jsonc)
  only when every account on every machine uses the same value, and write the account's config
  directory as `{{ .claudeDir }}`. Put settings shared only by personal accounts in
  [Claude personal settings](../managed/.chezmoitemplates/claude/settings/personal.jsonc), and keep
  work-account settings and the personal account's work-machine guards in the work **Secondary
  source**'s matching **Overlay directories**.
- Keep Codex's `ntn` and 1Password rules as review or deny guards that grant no access; keep account
  selection and vault instructions in
  [personal services](../managed/.chezmoitemplates/agents/personal-services.md).

## Settings ownership and modify scripts

- In Claude **Managed overlays**, manage model choices, plugin enablement, and UI preferences so
  every machine starts with the same defaults (the user overrides a single session with CLI flags
  such as `--model`). In Codex **Managed overlays**, manage shared behavior, subagent defaults, and
  UI and permission settings, and leave top-level `model` unmanaged so local selection persists.
- Runtime-generated state excluded from **Managed overlays** includes Claude `feedbackDrafts` and
  Antigravity `model`, `gcp`, and `trustedWorkspaces`.
- Leave Claude's `keybindings.json` unmanaged.
- Claude's [Modify script](../managed/.chezmoitemplates/modify_claude_settings.py) preserves local
  `hooks.SessionStart` groups; if you change or remove a managed `SessionStart` hook, document the
  live cleanup in [README.md](../README.md). Keep permission and sandbox arrays authoritative so
  removing a grant revokes it on apply.
- Antigravity's [Modify script](../managed/.chezmoitemplates/modify_antigravity_settings.py)
  replaces every array an overlay sets. Create Antigravity's
  [skills](../managed/private_dot_gemini/private_config/create_private_skills.json) and
  [plugin](../managed/private_dot_gemini/private_config/create_private_plugins.json.tmpl) manifests
  only when missing, and point the plugin manifest at the personal
  [skills checkout](../managed/run_onchange_before_05-skills-checkout.sh). Keep checkout setup
  independent of consuming harnesses and preserve local branches and edits.
- T3 Code uses
  [modify_personal_settings.py](../managed/.chezmoitemplates/modify_personal_settings.py), which
  appends to existing arrays rather than replacing them. Keep allow lists out of its overlay because
  removing an entry from source leaves it in live settings.

## Shared permissions

Permission changes balance agent autonomy against sandbox and review boundaries: overly strict
grants impede routine work, while overly broad grants expand what a script or subprocess can reach
without another review. Keep routine reads, project edits, and test runs working inside the sandbox,
and route consequential actions to review. When a change trades routine autonomy against review
coverage and neither side clearly wins, confirm the trade-off with the user before editing; when no
user can answer, preserve the stricter boundary and flag the choice.

- Define shared review criteria in `autoMode` in
  [Claude core settings](../managed/.chezmoitemplates/claude/settings/core.jsonc) and
  account-specific criteria in each account's **Managed overlays**. Codex's
  [Modify script](../managed/private_dot_codex/modify_private_config.toml) appends `~/.claude`'s
  rules to the cached or bundled reviewer policy; when translating Claude's rules, preserve what the
  user must name for authorization. Enforce unconditional denials in each harness's native rules
  where they can match the action.
- Keep Claude Code's built-in Git guidance through `$defaults` instead of duplicating it in
  `permissions.allow` or `permissions.deny`. Reserve `sandbox.excludedCommands` for commands that
  need commit signing, SSH, or protected credentials. In Codex, leave plain `git status` and
  `git diff` unmatched and use [git.rules](../managed/private_dot_codex/rules/git.rules) to route
  commands such as `git add` and `git reset` to review even when the sandbox would allow them.
- In [allowed-domains.json](../managed/.chezmoitemplates/agents/allowed-domains.json), put a host in
  `shared` only if every harness may skip host review for it; add harness-specific hosts to each
  harness's own list and keep private hosts in the appropriate **Secondary source**.
- Claude keeps package managers sandboxed and allows GitHub via `claude` because server-side auto
  mode reviews sandboxed commands. If review runs locally, remove GitHub and move package registries
  from `shared` to `codex` and `antigravity` so Claude must request those hosts per command.
- In Codex, keep service hosts such as GitHub and Notion unlisted so the network proxy requests
  review even for scripts (an explicit network deny blocks access). Use
  [Codex rules](../managed/private_dot_codex/rules/AGENTS.md) to prompt for sensitive commands on
  shared hosts, such as package installs and publication. Check MCP permissions separately because
  the shell proxy does not govern connectors.
- Keep pnpm lock directories narrow in
  [writable-paths.json](../managed/.chezmoitemplates/agents/writable-paths.json) because other tools
  keep sockets under the same runtime root. Protect `PATH` executable directories under writable
  tool roots with `read` in Codex and `write_file` `ask` rules in Antigravity. Codex and Antigravity
  protect only those directory entries: sandboxed Antigravity subprocesses still inherit writable
  parent directories, and shim targets and `mise exec` paths remain writable.
- Keep credential read denies in Claude and Antigravity native settings, and leave them out of the
  Codex baseline because Codex enforces read denies even after approval, blocking tool
  authentication.
