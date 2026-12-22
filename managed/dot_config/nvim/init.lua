-- Neovim: a light terminal IDE. Plain Vim (~/.vimrc) is the no-plugin editor.
-- Files under plugin/ load after this one, in name order.

-- The leader and the remaps shared with Vim. Source them before any other mapping.
vim.cmd.source(vim.fn.expand("~/.config/vim/keymaps.vim"))

-- vim.pack and several options below need Neovim 0.12. On an older Neovim, keep the shared
-- keymaps and skip the rest, including this config's plugin/ files.
if vim.fn.has("nvim-0.12") == 0 then
  vim.o.loadplugins = false
  vim.api.nvim_echo(
    { { "This config needs Neovim 0.12 or later; loaded the shared keymaps only.", "WarningMsg" } },
    true,
    {}
  )
  return
end

-- Interface
vim.o.number = true
vim.o.relativenumber = true
vim.o.cursorline = true
vim.o.colorcolumn = "+1"
vim.o.signcolumn = "yes"
vim.o.showmode = false
vim.o.scrolloff = 10
vim.o.splitright = true
vim.o.splitbelow = true
vim.o.mouse = "a"
vim.o.winborder = "rounded"
vim.o.inccommand = "split"

-- Editing
vim.o.confirm = true
vim.o.undofile = true
vim.o.breakindent = true
vim.o.textwidth = 100
vim.opt.formatoptions:remove("t")
vim.o.updatetime = 250
vim.o.clipboard = "unnamedplus"

-- Search
vim.o.ignorecase = true
vim.o.smartcase = true

-- Indentation: four spaces unless .editorconfig or a filetype says otherwise.
vim.o.tabstop = 8
vim.o.shiftwidth = 4
vim.o.softtabstop = 4
vim.o.expandtab = true
vim.o.shiftround = true

-- Run a project's .nvim.lua after asking to trust it. Projects use it for editor settings that
-- differ from this config, such as vim.g.format_on_save.
vim.o.exrc = true

local group = vim.api.nvim_create_augroup("user.init", {})

-- Plugins. nvim-pack-lock.json, next to this file, pins each revision. Run `update-nvim-plugins`
-- in a shell to update them; see plugin/pack.lua.
local function gh(repo)
  return "https://github.com/" .. repo
end

local plugins = {
  { src = gh("catppuccin/nvim"), name = "catppuccin" },
  gh("folke/tokyonight.nvim"),
  { src = gh("nvim-treesitter/nvim-treesitter"), version = "main" },
  gh("neovim/nvim-lspconfig"),
  gh("stevearc/conform.nvim"),
  gh("lewis6991/gitsigns.nvim"),
  gh("folke/which-key.nvim"),
  gh("nvim-mini/mini.nvim"),
}

-- The plugins update-nvim-plugins may pin and record in the tracked lockfile. Set this before
-- installing, so a failed install is still reported as missing. A plugin that a machine-local
-- file adds stays off the list.
vim.g.pack_plugins = vim.tbl_map(function(spec)
  return type(spec) == "table" and spec.name or vim.fs.basename(spec.src or spec)
end, plugins)

-- Install without asking: the lockfile pins every source and revision, and the plugin sync that
-- `chezmoi apply` runs has no UI to answer a prompt.
vim.pack.add(plugins, { confirm = false })

-- chezmoi renders lua/color_theme.lua for the machine's theme. The plugin update workflow copies this
-- directory without rendering it, so fall back when the file is missing.
local has_theme, color_theme = pcall(require, "color_theme")
vim.cmd.colorscheme(has_theme and color_theme or "catppuccin-mocha")

vim.api.nvim_create_autocmd("TextYankPost", {
  group = group,
  desc = "Highlight yanked text",
  callback = function()
    vim.hl.on_yank()
  end,
})

vim.api.nvim_create_autocmd("FileType", {
  group = group,
  desc = "Keep textwidth for colorcolumn and gq without hard-wrapping lines while typing",
  callback = function()
    vim.opt_local.formatoptions:remove("t")
  end,
})

vim.api.nvim_create_autocmd("BufReadPost", {
  group = group,
  desc = "Return to the last cursor position when reopening a file",
  callback = function(ev)
    local ft = vim.bo[ev.buf].filetype
    if ft == "gitcommit" or ft == "gitrebase" then
      return
    end
    local mark = vim.api.nvim_buf_get_mark(ev.buf, '"')
    if mark[1] > 1 and mark[1] <= vim.api.nvim_buf_line_count(ev.buf) then
      pcall(vim.api.nvim_win_set_cursor, 0, mark)
    end
  end,
})

vim.api.nvim_create_autocmd("FileType", {
  group = group,
  pattern = "make",
  desc = "Makefiles need hard tabs",
  command = "setlocal noexpandtab",
})
