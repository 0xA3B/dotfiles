# Managed Configuration Instructions

These instructions define source-state and coordination rules shared across managed configuration.
More specific `AGENTS.md` files retain implementation details for their directories.

## Modify Scripts and Configuration Overlays

- Treat `*.managed.*` and `*.managed` overlays as authoritative for the keys or settings they
  contain.
- Treat `*.default.*` and `*.default` overlays as bootstrap values that fill missing keys without
  changing existing live values. Treat `*.default.md` as a whole-file default: create its target
  only when absent, and never merge into or rewrite an existing instruction file. Keep a default
  overlay ignored permanently; its adjacent modify script must read it from source state and
  implement and test that merge order.
- Use templates to select configuration by machine or environment. Use a default overlay when the
  same key may drift after bootstrap; a work-machine check and a default overlay solve different
  problems.
- For Codex, keep marketplace sources and machine-independent enforcement settings managed. Keep
  environment-specific policy text, model choices, shell integration, plugin enablement, and
  user-selectable UI preferences as defaults.
- For Claude, manage every setting, including model choices, plugin enablement, and UI preferences,
  so every machine starts each session with the same settings. To change a default, edit its
  overlay: the next apply reverts what slash commands write to the live file, and the user changes a
  single session with CLI flags such as `--model`.
- Leave runtime-generated state, such as `feedbackDrafts`, out of every overlay.
- Keep modify scripts executable through PEP 723 metadata, and declare any third-party runtime
  dependencies inline.
- When a modify script uses the helper library, import it from the repository-root `tools`
  directory. With `.chezmoiroot`, `CHEZMOI_SOURCE_DIR` resolves to `managed/`, so the repository
  root is its parent.

## Reference Agent Configuration

- [`private_dot_claude`](private_dot_claude) and [`dot_codex`](dot_codex) contain public-safe agent
  configuration. Their overlays, including `AGENTS.default.md`, remain permanently source-only.
  Future adjacent modify scripts must read those overlays directly from source state.
- Claude settings come from the `settings.json.d` overlay directories in
  [`private_dot_claude`](private_dot_claude) and
  [`private_dot_claude-personal`](private_dot_claude-personal), whose one-line `.tmpl` overlays
  render [`claude/settings/core.jsonc`](.chezmoitemplates/claude/settings/core.jsonc) for every
  account and [`claude/settings/personal.jsonc`](.chezmoitemplates/claude/settings/personal.jsonc)
  for the personal account. Put a setting in `core.jsonc` only when every account on every machine
  uses the same value, and write the account's own config directory as `{{ .claudeDir }}`. The work
  source supplies the work account's settings and the personal account's work-machine guard rules in
  the same overlay directories; keep both out of this repository.
- Claude user instructions materialize as whole files through `chezmoi apply`.
  [`claude/user.md`](.chezmoitemplates/claude/user.md) renders to `CLAUDE.md` for every Claude
  account, and [`claude/personal-services.md`](.chezmoitemplates/claude/personal-services.md)
  renders to `rules/personal-services.md` for the personal account only. The personal account's
  config directory is `~/.claude-personal` on work machines and `~/.claude` elsewhere;
  `.chezmoiignore.tmpl` selects targets by `work_machine`. Edit the templates; the one-line `.tmpl`
  targets under `private_dot_claude` and `private_dot_claude-personal` only render them.
- Claude keybindings materialize the same way:
  [`claude/keybindings.json`](.chezmoitemplates/claude/keybindings.json) renders to
  `keybindings.json` for every Claude account. Its `meta+enter` binding depends on the `cmd+enter`
  keybind in [`dot_config/ghostty/config`](dot_config/ghostty/config); change them together.
- Keep `claude/user.md` true for both accounts on every machine, and `claude/personal-services.md`
  true for the personal account on every machine. Keep machine- and account-specific guidance in
  rule files outside this repository.
- Edit `dot_codex/AGENTS.default.md` and the Claude templates independently. Their overlapping
  sections may drift until the user asks to reconcile them.
- The two harnesses review package-manager commands differently on purpose. Codex routes them to
  approval through `dot_codex/rules/package-managers.rules`. Claude keeps them sandboxed, where
  server-side auto-mode review covers every sandboxed command. `sandbox.excludedCommands` in
  `claude/settings/core.jsonc` lists only commands that need what the sandbox withholds: commit
  signing, SSH remotes, or credentials outside it. The package registries and GitHub hosts in its
  `allowedDomains` rely on that server-side review; where review runs locally, remove them so the
  per-command host review fires.
- Codex `.rules` files under `dot_codex/rules/` materialize through `chezmoi apply`. Treat edits to
  those files as active configuration changes; editing an ignored overlay does not change the
  corresponding live configuration.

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
