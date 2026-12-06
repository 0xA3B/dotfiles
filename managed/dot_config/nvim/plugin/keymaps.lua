-- Neovim-only keymaps. The remaps shared with Vim live in ~/.config/vim/keymaps.vim. Keys that
-- call an editor feature, such as <leader>/ and <leader>sf, use the same key in Vim and VS Code.

local map = vim.keymap.set

map("n", "<Esc>", "<cmd>nohlsearch<CR>")
map("t", "<Esc><Esc>", "<C-\\><C-n>", { desc = "Exit terminal mode" })
map("n", "<leader>q", vim.diagnostic.setloclist, { desc = "Diagnostics to location list" })

-- Search with mini.pick and mini.extra (configured in plugin/ui.lua).
local extra = require("mini.extra")
local pick = require("mini.pick")
local function find_files()
  if vim.fn.executable("rg") == 1 then
    pick.builtin.cli({
      command = { "rg", "--files", "--hidden", "--glob", "!.git/", "--color=never" },
    }, {
      source = {
        name = "Files",
        show = function(buf_id, items, query)
          pick.default_show(buf_id, items, query, { show_icons = true })
        end,
      },
    })
  else
    pick.builtin.files()
  end
end
map("n", "<leader>sf", find_files, { desc = "Search files" })
map("n", "<leader>sg", pick.builtin.grep_live, { desc = "Search by grep" })
map("n", "<leader>/", pick.builtin.grep_live, { desc = "Search by grep" })
map("n", "<leader>sw", function()
  pick.builtin.grep({ pattern = vim.fn.expand("<cword>") })
end, { desc = "Search word under cursor" })
map("n", "<leader>sb", function()
  extra.pickers.buf_lines({ scope = "current" })
end, { desc = "Search in buffer" })
map("n", "<leader>sd", extra.pickers.diagnostic, { desc = "Search diagnostics" })
map("n", "<leader>ss", function()
  extra.pickers.lsp({ scope = "document_symbol" })
end, { desc = "Search document symbols" })
map("n", "<leader>sh", pick.builtin.help, { desc = "Search help" })
map("n", "<leader>sk", extra.pickers.keymaps, { desc = "Search keymaps" })
map("n", "<leader>sr", pick.builtin.resume, { desc = "Resume last search" })
map("n", "<leader>s.", extra.pickers.oldfiles, { desc = "Search recent files" })
map("n", "<leader><leader>", pick.builtin.buffers, { desc = "Switch buffer" })

-- File explorer, opened at the current file (configured in plugin/ui.lua).
map("n", "<leader>e", function()
  local file = vim.api.nvim_buf_get_name(0)
  require("mini.files").open(vim.uv.fs_stat(file) and file or nil)
end, { desc = "File explorer" })

-- Completion menu: <Tab> and <S-Tab> move through items or snippet stops, <CR> accepts the
-- selected item.
map({ "i", "s" }, "<Tab>", function()
  if vim.fn.pumvisible() == 1 then
    return "<C-n>"
  elseif vim.snippet.active({ direction = 1 }) then
    return "<Cmd>lua vim.snippet.jump(1)<CR>"
  end
  return "<Tab>"
end, { expr = true, desc = "Next completion item or snippet stop" })
map({ "i", "s" }, "<S-Tab>", function()
  if vim.fn.pumvisible() == 1 then
    return "<C-p>"
  elseif vim.snippet.active({ direction = -1 }) then
    return "<Cmd>lua vim.snippet.jump(-1)<CR>"
  end
  return "<S-Tab>"
end, { expr = true, desc = "Previous completion item or snippet stop" })
-- Mapped here before plugin/ui.lua runs mini.pairs.setup(), which skips <CR> when already mapped.
map("i", "<CR>", function()
  if vim.fn.pumvisible() == 1 and vim.fn.complete_info({ "selected" }).selected ~= -1 then
    return vim.keycode("<C-y>")
  end
  return require("mini.pairs").cr() -- returns keys with keycodes already replaced
end, { expr = true, replace_keycodes = false, desc = "Accept the selected completion item" })
