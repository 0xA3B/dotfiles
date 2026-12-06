# Neovim Instructions

## Change Rules

- Before you add a plugin, check whether a Neovim built-in or a `mini.nvim` module covers the need.
- To add a plugin, add it to the `vim.pack.add()` call in `init.lua`, apply, and start Neovim, which
  installs the plugin and adds it to the live `~/.config/nvim/nvim-pack-lock.json`. Then run
  `chezmoi re-add ~/.config/nvim/nvim-pack-lock.json` and commit the lockfile with `init.lua`. The
  lockfile is the pin for every machine, and Renovate does not track it.
- To update plugins, run `update-nvim-plugins`, which pins each plugin to its newest commit older
  than the three-day cooldown and copies the lockfile into the chezmoi source directory. Do not
  update with a bare `vim.pack.update()`, which ignores the cooldown.
- Keep machine-local plugins out of `init.lua`'s `vim.pack.add()` call and out of the tracked
  lockfile. `update-nvim-plugins` stops when the live lockfile lists a plugin that `init.lua` does
  not add.
- Do not install language servers or formatters from Neovim. Neovim runs the ones on `PATH`, so add
  a tool's default version to `managed/dot_config/mise/config.toml`.
- Put general Neovim-only mappings in `plugin/keymaps.lua`. Keep a mapping that belongs to one
  feature, or that is buffer-local, in the `plugin/*.lua` file that configures the feature, such as
  `plugin/lsp.lua`.
- Prefer leader-based mappings over shadowing built-in normal-mode commands so default motions stay
  available.
- Read project-specific editor settings from a project's `.nvim.lua`, such as
  `vim.g.format_on_save`. Do not parse `.vscode/settings.json`.
