-- Formatting with conform.nvim. Formatters are found on PATH, so mise and a project's virtual
-- environment decide which version runs.

-- Filetypes formatted on save, matching the VS Code user settings. A project overrides entries
-- in its .nvim.lua, for example: vim.g.format_on_save = { json = true, python = false }
local format_on_save = {
  javascript = true,
  javascriptreact = true,
  lua = true,
  markdown = true,
  python = true,
  typescript = true,
  typescriptreact = true,
}

local oxfmt = { "oxfmt" }

-- Apply oxlint's safe fixes, as VS Code's source.fixAll.oxc does on save. The server answers
-- with an edit that Neovim applies while this call waits.
local function oxlint_fix(bufnr)
  for _, client in ipairs(vim.lsp.get_clients({ bufnr = bufnr, name = "oxlint" })) do
    client:request_sync("workspace/executeCommand", {
      command = "oxc.fixAll",
      arguments = { { uri = vim.uri_from_bufnr(bufnr) } },
    }, 1000, bufnr)
  end
end

require("conform").setup({
  formatters_by_ft = {
    fish = { "fish_indent" },
    javascript = oxfmt,
    javascriptreact = oxfmt,
    json = oxfmt,
    jsonc = oxfmt,
    lua = { "stylua" },
    markdown = oxfmt,
    -- The same steps as VS Code's source.fixAll.ruff, source.organizeImports.ruff, and format.
    python = { "ruff_fix", "ruff_organize_imports", "ruff_format" },
    bash = { "shfmt" },
    sh = { "shfmt" },
    toml = { "tombi" },
    typescript = oxfmt,
    typescriptreact = oxfmt,
    yaml = oxfmt,
    zsh = { "shfmt" },
  },
  -- Use the language server's formatter, such as gopls, when no formatter is listed.
  default_format_opts = { lsp_format = "fallback" },
  format_on_save = function(bufnr)
    local filetype = vim.bo[bufnr].filetype
    local enabled = (vim.g.format_on_save or {})[filetype]
    if enabled == nil then
      enabled = format_on_save[filetype]
    end
    if enabled then
      oxlint_fix(bufnr)
      return { timeout_ms = 2000 }
    end
  end,
})

vim.keymap.set({ "n", "x" }, "<leader>f", function()
  require("conform").format({ async = true })
end, { desc = "Format buffer or selection" })
