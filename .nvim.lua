-- Neovim project settings, the counterpart of .vscode/settings.json. This repository formats
-- these filetypes on save in addition to the ones the user config already covers.
vim.g.format_on_save = {
  bash = true,
  json = true,
  jsonc = true,
  sh = true,
  toml = true,
  yaml = true,
  zsh = true,
}
