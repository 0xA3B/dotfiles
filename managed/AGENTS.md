# Managed configuration instructions

Shared source-state rules for files under `managed/`.

## Modify scripts

- Leave runtime-generated state out of every **Managed overlay**.
- Keep **Modify scripts** executable through PEP 723 metadata, and declare third-party runtime
  dependencies inline.
- When a **Modify script** uses the helper library, import it from the repository-root `tools`
  directory. With `.chezmoiroot`, `CHEZMOI_SOURCE_DIR` resolves to `managed/`, so the repository
  root is its parent.

## Color themes

- Name each tool's color theme in [`.chezmoidata/themes.toml`](.chezmoidata/themes.toml) and read it
  from configs as `(index .themes .color_theme).<tool>`. When a config is code that a formatter or
  linter checks, keep the config plain and put the theme name in a small template beside it, as
  [`color_theme.lua.tmpl`](dot_config/nvim/lua/color_theme.lua.tmpl) does for Neovim.
- When you add a tool with a color theme, set a value for every theme. When you add a theme, also
  add it to the choices in [`.chezmoi.toml.tmpl`](.chezmoi.toml.tmpl).

## Shell conventions

- [`dot_config/fish`](dot_config/fish) is the canonical shell configuration. Implement shared
  behavior in fish first, then mirror it idiomatically in [`dot_config/zsh`](dot_config/zsh) unless
  the behavior is shell-specific or intentionally divergent. Match user-facing behavior rather than
  syntax. When fish and zsh intentionally diverge, keep the divergence minimal and document why in
  nearby comments.
- [`dot_local/bin`](dot_local/bin) holds shims applied to `~/.local/bin`, which both shells keep
  first on `PATH`. Choose where new shell behavior lives by scope:
  - **Shim ([`dot_local/bin`](dot_local/bin))**: The command never mutates the live shell session,
    should behave identically for every caller (scripts, agents, and non-interactive shells), and
    would otherwise be duplicated per shell.
  - **Shell configuration (`functions/`, `conf.d/`)**: The behavior changes live shell state
    (environment variables, `source`, `exec`), is inherently shell-specific, or must run during
    shell startup.
  - **Interactive abbreviation or alias**: The behavior is only a keystroke convenience for an
    interactive shell.
- A shim that shadows a real binary changes behavior for every process on the machine. Shadow
  deliberately and document why in the shim; give new commands distinct names, such as `opsvc`.
- Write thin shims in POSIX `sh`. If a shim orchestrates commands or filters a JSON stream with `jq`
  (such as `update-all-unattended` or `codex-commit`), keep it in shell, using bash when it needs
  arrays or `PIPESTATUS`. When a shim grows configuration parsing or data-structure logic (such as
  `generate-completions`), move it to a self-contained, standard-library-only Python script and wire
  it into `pyproject.toml`'s Ruff and ty configuration. Test every shim with logic, in either
  language, per [`tests/AGENTS.md`](../tests/AGENTS.md).

### Completions

- Track handwritten shell completions in each shell's `completions/` directory; keep generated
  completions untracked unless explicitly requested.
- Register generated completions for both shells in
  [`config.json`](dot_config/generate-completions/config.json) (consumed by
  [`generate-completions`](dot_local/bin/executable_generate-completions)) rather than per-shell
  generation functions. Keep machine-local commands in
  `~/.config/generate-completions/config.local.json`.

## Editor conventions

- [`dot_vimrc.tmpl`](dot_vimrc.tmpl) configures plain Vim as a basic editor with no plugins.
  [`dot_config/nvim`](dot_config/nvim) is a light terminal IDE. The
  [managed VS Code settings](<private_Library/private_Application Support/private_Code/User>)
  configure the main editor. [Zed](dot_config/zed) uses its built-in Vim mode.
- Give a key the same meaning across editors. Use native bindings where they match, and leave the
  key unmapped where an editor has no equivalent feature.
- Define the leader and each remap built only from Vim keys (such as `jj` to exit insert mode,
  clear-search, and open-line) in [`dot_config/vim/keymaps.vim`](dot_config/vim/keymaps.vim), which
  Vim and Neovim both source. Mirror these remaps in VSCodeVim settings and the
  [Zed keymap](dot_config/zed/private_keymap.json).
- Keep each editor's implementation of a key and its host-only settings in its own configuration.
  Put Neovim plugin and language-server mappings under `dot_config/nvim`, not in
  `dot_config/vim/keymaps.vim`, and keep VS Code host settings (such as `vim.handleKeys` and
  extension affinity) in the VS Code settings.
- Keep formatters, format-on-save defaults and language servers aligned across Neovim, VS Code and
  Zed. Keep shared whitespace rules in [EditorConfig](../.editorconfig).
- Add Zed extensions to [`extensions.managed.json`](dot_config/zed/extensions.managed.json), which
  the [Managed overlay](dot_config/zed/settings.managed.jsonc.tmpl) reads, so each extension gets
  the same manual update policy.
