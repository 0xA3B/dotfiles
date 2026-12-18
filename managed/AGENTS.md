# Managed Configuration Instructions

These instructions define source-state and coordination rules shared across managed configuration.
More specific `AGENTS.md` files retain implementation details for their directories.

## Modify Scripts and Configuration Overlays

- Treat `*.managed.*` and `*.managed` overlays as authoritative for the keys or settings they
  contain.
- Manage user instructions as whole files so updates reach existing machines.
- Use templates to select settings by machine or account.
- For Claude and Codex, manage every setting, including model choices, plugin enablement, and UI
  preferences, so every machine starts each session with the same settings. To change a default,
  edit its overlay: the next apply reverts what slash commands or the Codex app write to the live
  file, and the user changes a single session with CLI flags such as `--model`.
- Leave runtime-generated state, such as `feedbackDrafts`, out of every overlay.
- Keep modify scripts executable through PEP 723 metadata, and declare any third-party runtime
  dependencies inline.
- When a modify script uses the helper library, import it from the repository-root `tools`
  directory. With `.chezmoiroot`, `CHEZMOI_SOURCE_DIR` resolves to `managed/`, so the repository
  root is its parent.

## Agent configuration

- Edit [shared instructions](.chezmoitemplates/agents/user.md) for guidance that every harness can
  follow. Keep shell, sandbox, and delegation mechanics in each harness's template.
  [Personal services](.chezmoitemplates/agents/personal-services.md) apply only to personal
  accounts. Keep source guidance ignored and allow only the specific user targets in
  [the ignore template](.chezmoiignore.tmpl).
- Claude and Codex share [writable tool directories](.chezmoitemplates/agents/writable-paths.json).
  Keep pnpm lock directories narrow because other tools keep sockets under the same runtime root.
  Keep credential read denies in Claude and Antigravity's native settings. Leave them out of the
  Codex baseline because even approved commands cannot read denied paths to authenticate.
- Claude settings come from the `settings.json.d` overlay directories in
  [`private_dot_claude`](private_dot_claude) and
  [`private_dot_claude-personal`](private_dot_claude-personal), whose `.tmpl` overlays render
  [`claude/settings/core.jsonc`](.chezmoitemplates/claude/settings/core.jsonc) for every account and
  [`claude/settings/personal.jsonc`](.chezmoitemplates/claude/settings/personal.jsonc) for the
  personal account. Put a setting in `core.jsonc` only when every account on every machine uses the
  same value, and write the account's own config directory as `{{ .claudeDir }}`. The work source
  supplies the work account's settings and the personal account's work-machine guard rules in the
  same overlay directories; keep both out of this repository.
- Claude user instructions materialize as whole files through `chezmoi apply`.
  [`claude/user.md`](.chezmoitemplates/claude/user.md) renders to `CLAUDE.md` for every Claude
  account, and [`agents/personal-services.md`](.chezmoitemplates/agents/personal-services.md)
  renders to `rules/personal-services.md` for the personal account only. The personal account's
  config directory is `~/.claude-personal` on work machines and `~/.claude` elsewhere;
  `.chezmoiignore.tmpl` selects targets by `work_machine`. Edit shared text in the templates so both
  Claude accounts receive the change.
- Leave Claude's `keybindings.json` to the user and local integrations. In Claude settings, the
  [Modify script](.chezmoitemplates/modify_claude_settings.py) preserves local `hooks.SessionStart`
  groups. Changing or removing a managed `SessionStart` hook leaves its old command in live
  settings. Document the required cleanup in [README.md](../README.md) with that change. Keep
  permission and sandbox arrays authoritative so removing a grant revokes it on apply.
- The Codex [Modify script](private_dot_codex/modify_private_config.toml) applies the
  [Overlay directory](private_dot_codex/config.toml.d) and writes `auto_review.policy` from the
  cached or bundled reviewer policy and the Claude `autoMode` rules of `~/.claude`. Preserve what
  the user must name when translating Claude's authorization criteria. Change review rules in the
  Claude settings, and put deterministic decisions in [Codex rules](private_dot_codex/rules). Keep
  the shared sandbox hosts in
  [`agents/allowed-domains.json`](.chezmoitemplates/agents/allowed-domains.json).
- Codex's `ntn` and 1Password rules require review or deny credential disclosure on every machine.
  They grant no access. Keep account selection and vault instructions in
  [personal services](.chezmoitemplates/agents/personal-services.md).
- Create Antigravity's [skills](private_dot_gemini/private_config/create_private_skills.json) and
  [plugin](private_dot_gemini/private_config/create_private_plugins.json.tmpl) manifests only when
  missing. Point the plugin manifest at the personal
  [skills checkout](run_onchange_before_05-skills-checkout.sh). Keep checkout setup independent of
  the harnesses that consume it. Preserve local branches and edits.
- Only Claude has a separate personal account on work machines. Gate personal Codex settings,
  Antigravity, and T3 Code on `work_machine`. The
  [personal settings Modify script](.chezmoitemplates/modify_personal_settings.py) adds restrictions
  to existing arrays. Keep allow lists out of it because removing an entry from the source leaves it
  in place on existing machines.
- Claude and Codex review package-manager commands differently on purpose. Codex routes them to
  approval through `private_dot_codex/rules/package-managers.rules`. Claude keeps them sandboxed,
  where server-side auto-mode review covers every sandboxed command. `sandbox.excludedCommands` in
  `claude/settings/core.jsonc` lists only commands that need what the sandbox withholds: commit
  signing, SSH remotes, or credentials outside it. The package registries and GitHub hosts in its
  `allowedDomains` rely on that server-side review; where review runs locally, remove them so the
  per-command host review fires.

## Shell Conventions

- [`dot_config/fish`](dot_config/fish) is the canonical shell configuration. Implement shared
  behavior in fish first, then mirror it in [`dot_config/zsh`](dot_config/zsh) unless the behavior
  is shell-specific or intentionally divergent.
- Keep shell implementations idiomatic to their shell. Match user-facing behavior rather than
  syntax.
- [`dot_local/bin`](dot_local/bin) holds the shims applied to `~/.local/bin`, which the shells keep
  first on `PATH`. Decide between a shim and shell configuration with this matrix:

  | Put it in                                     | When                                                                                                                                                                                                                              |
  | --------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
  | Shim ([`dot_local/bin`](dot_local/bin))       | The command never mutates the live shell session, should behave identically for every caller (scripts, agents, and non-interactive shells included), and its logic is shell-agnostic and would otherwise be duplicated per shell. |
  | Shell configuration (`functions/`, `conf.d/`) | The behavior changes live shell state (environment variables, `source`, `exec`), is inherently shell-specific, or must run during shell startup.                                                                                  |
  | Interactive abbreviation or alias             | The behavior is only a keystroke convenience for an interactive shell.                                                                                                                                                            |

- A shim that shadows a real binary's name changes behavior for every process on the machine. Shadow
  deliberately and document why in the shim; give new commands distinct names, such as `opsvc`.
- Write shims in POSIX `sh` while they stay thin wrappers. If a shim's logic orchestrates commands
  or filters a JSON stream with `jq`, such as `update-all-unattended` or `codex-commit`, keep it in
  shell, using bash when it needs arrays or `PIPESTATUS`. Otherwise, when a shim grows configuration
  parsing or data-structure logic, move it to a self-contained, standard-library-only Python script,
  such as `generate-completions`, and wire it into the Python lint and type-check surface. Test
  every shim that holds logic, in either language, as [`tests/AGENTS.md`](../tests/AGENTS.md)
  describes.

### Completions

- Handwritten shell completions may be tracked; generated completions should remain untracked unless
  explicitly requested.
- Completion generation for both shells is handled by the shared
  [`generate-completions`](dot_local/bin/executable_generate-completions) shim. Its registry is the
  chezmoi-managed [`config.json`](dot_config/generate-completions/config.json), rather than
  per-shell generation functions.
- Machine-local commands belong in `~/.config/generate-completions/config.local.json`. A
  `run_onchange_` script reruns generation on `chezmoi apply` when the managed registry changes.

## Editor Conventions

- [`dot_vimrc`](dot_vimrc) configures plain Vim as a basic editor with no plugins.
  [`dot_config/nvim`](dot_config/nvim) is a light terminal IDE. The
  [managed VS Code settings](<private_Library/private_Application Support/private_Code/User>)
  configure the main editor, with Vim-style editing from the VS Code Vim extension.
- Give a key the same meaning in all three editors. When you add or change a mapping in one editor,
  make the matching change in the other two, or leave the key unmapped where the editor has no
  equivalent feature.
- Define the leader and each remap built only from Vim keys, such as `jj` to exit insert mode,
  clear-search, and open-line, in [`dot_config/vim/keymaps.vim`](dot_config/vim/keymaps.vim), which
  Vim and Neovim both source. The VS Code Vim extension cannot read that file and runs Neovim only
  for Ex commands, so repeat each of those remaps in the VS Code settings.
- Keep each editor's implementation of a key, and its host-only settings, in its own configuration.
  Put Neovim plugin and language-server mappings under `dot_config/nvim`, not in
  `dot_config/vim/keymaps.vim`, and keep VS Code host settings, such as `vim.handleKeys` and
  extension affinity, in the VS Code settings.
- When you change a formatter, a format-on-save default, or a language-server setting in
  `dot_config/nvim` or in the managed VS Code settings, make the matching change in the other.
