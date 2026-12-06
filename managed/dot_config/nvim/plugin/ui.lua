-- Interface and editing plugins.

-- mini.nvim: icons, statusline, picker, file explorer, text objects, surround, and auto-pairs.
require("mini.icons").setup()
require("mini.statusline").setup()
require("mini.pick").setup({
  mappings = {
    move_down = "<C-j>",
    move_up = "<C-k>",
  },
})
require("mini.extra").setup()
require("mini.files").setup()
require("mini.ai").setup()
require("mini.pairs").setup()
-- Use the vim-surround keys (ys, ds, cs, and S in visual mode), which the VS Code Vim extension
-- also uses, instead of mini.surround's default `s` prefix.
require("mini.surround").setup({
  mappings = {
    add = "ys",
    delete = "ds",
    replace = "cs",
    find = "",
    find_left = "",
    highlight = "",
    update_n_lines = "",
    suffix_last = "",
    suffix_next = "",
  },
  search_method = "cover_or_next",
})
vim.keymap.del("x", "ys")
vim.keymap.set("x", "S", [[:<C-u>lua MiniSurround.add('visual')<CR>]], { silent = true })
vim.keymap.set("n", "yss", "ys_", { remap = true })

require("which-key").setup({
  spec = {
    { "<leader>s", group = "Search" },
    { "<leader>h", group = "Git hunk", mode = { "n", "v" } },
    { "<leader>t", group = "Toggle" },
  },
})

require("gitsigns").setup({
  on_attach = function(bufnr)
    local gitsigns = require("gitsigns")
    local function map(mode, lhs, rhs, desc)
      vim.keymap.set(mode, lhs, rhs, { buffer = bufnr, desc = desc })
    end

    -- Keep ]c and [c as change jumps in diff mode.
    map("n", "]c", function()
      if vim.wo.diff then
        vim.cmd.normal({ "]c", bang = true })
      else
        gitsigns.nav_hunk("next")
      end
    end, "Next git change")
    map("n", "[c", function()
      if vim.wo.diff then
        vim.cmd.normal({ "[c", bang = true })
      else
        gitsigns.nav_hunk("prev")
      end
    end, "Previous git change")

    map("n", "<leader>hs", gitsigns.stage_hunk, "Stage hunk")
    map("n", "<leader>hr", gitsigns.reset_hunk, "Reset hunk")
    map("n", "<leader>hp", gitsigns.preview_hunk, "Preview hunk")
    map("n", "<leader>hb", gitsigns.blame_line, "Blame line")
    map("n", "<leader>hd", gitsigns.diffthis, "Diff against index")
    map("v", "<leader>hs", function()
      gitsigns.stage_hunk({ vim.fn.line("."), vim.fn.line("v") })
    end, "Stage selected lines")
    map("v", "<leader>hr", function()
      gitsigns.reset_hunk({ vim.fn.line("."), vim.fn.line("v") })
    end, "Reset selected lines")
  end,
})
