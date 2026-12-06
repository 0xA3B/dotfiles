-- Tree-sitter highlighting. nvim-treesitter installs parsers and queries; Neovim does the rest.

vim.g.treesitter_parsers = {
  "bash",
  "css",
  "diff",
  "dockerfile",
  "fish",
  "git_config",
  "gitcommit",
  "go",
  "gomod",
  "html",
  "javascript",
  "json",
  "lua",
  "luadoc",
  "make",
  "markdown",
  "markdown_inline",
  "python",
  "query",
  "toml",
  "tsx",
  "typescript",
  "vim",
  "vimdoc",
  "yaml",
  "zsh",
}

-- Building a parser needs the tree-sitter CLI, which the machine-wide mise config installs. A
-- headless Neovim leaves the install to :PackCheck, which waits for it and reports a failure.
if vim.fn.executable("tree-sitter") == 1 and not vim.list_contains(vim.v.argv, "--headless") then
  -- Skips parsers that are already installed.
  require("nvim-treesitter").install(vim.g.treesitter_parsers)
end

vim.api.nvim_create_autocmd("FileType", {
  group = vim.api.nvim_create_augroup("user.treesitter", {}),
  desc = "Start tree-sitter highlighting and indentation when the filetype has a parser",
  callback = function(ev)
    if pcall(vim.treesitter.start, ev.buf) then
      local lang = vim.treesitter.language.get_lang(ev.match)
      if lang and vim.treesitter.query.get(lang, "indents") then
        vim.bo[ev.buf].indentexpr = "v:lua.require'nvim-treesitter'.indentexpr()"
      end
    end
  end,
})
