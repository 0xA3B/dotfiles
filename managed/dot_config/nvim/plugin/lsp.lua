-- Language servers. nvim-lspconfig supplies each server's command, filetypes, and root markers.
-- Servers are found on PATH, so mise and a project's virtual environment decide which version
-- runs; the machine-wide mise config installs a default for each.

-- Mirror the VS Code ty settings.
vim.lsp.config("ty", {
  init_options = { experimental = { useUv = "on" } },
  settings = { ty = { completions = { completeFunctionParentheses = true } } },
})

-- ty answers hover for Python; ruff provides lint diagnostics and code actions.
vim.lsp.config("ruff", {
  on_attach = function(client)
    client.server_capabilities.hoverProvider = false
  end,
})

-- Teach lua_ls the Neovim runtime unless the project has its own .luarc.json.
vim.lsp.config("lua_ls", {
  on_init = function(client)
    local root = client.workspace_folders
      and client.workspace_folders[1]
      and client.workspace_folders[1].name
    if
      root and (vim.uv.fs_stat(root .. "/.luarc.json") or vim.uv.fs_stat(root .. "/.luarc.jsonc"))
    then
      return
    end
    client.config.settings.Lua = vim.tbl_deep_extend("force", client.config.settings.Lua, {
      runtime = { version = "LuaJIT", path = { "lua/?.lua", "lua/?/init.lua" } },
      workspace = {
        checkThirdParty = false,
        library = { vim.env.VIMRUNTIME, "${3rd}/luv/library" },
      },
    })
  end,
})

-- Leave TOML formatting, hover and completion to Tombi.
vim.lsp.config("mise", {
  init_options = { formatting = false, hover = false, completion = false },
})

-- Like VS Code's oxc.requireConfig: start oxlint only in a project with an oxlint config file.
-- nvim-lspconfig's root_dir also accepts a package.json that depends on oxlint, and starts the
-- server without a root when it finds nothing.
vim.lsp.config("oxlint", {
  root_dir = function(bufnr, on_dir)
    local root = vim.fs.root(bufnr, { ".oxlintrc.json", ".oxlintrc.jsonc", "oxlint.config.ts" })
    if root then
      on_dir(root)
    end
  end,
})

vim.lsp.enable({
  "bashls", -- shell, with shellcheck diagnostics
  "gopls",
  "lua_ls",
  "mise",
  "oxlint",
  "ruff",
  "tombi",
  "tsc", -- TypeScript 7's built-in server
  "ty",
})

vim.diagnostic.config({
  severity_sort = true,
  virtual_text = { source = "if_many" },
  float = { source = "if_many" },
})

-- Complete as you type from the language server, then from open buffers.
vim.o.autocomplete = true
vim.o.complete = "o,.,w,b"
vim.o.completeopt = "menuone,noselect,popup,fuzzy"

-- Neovim maps the rest by default: grn rename, gra code action, grr references,
-- gri implementation, grt type definition, gO document symbols, and K hover.
vim.api.nvim_create_autocmd("LspAttach", {
  group = vim.api.nvim_create_augroup("user.lsp", {}),
  callback = function(ev)
    local client = assert(vim.lsp.get_client_by_id(ev.data.client_id))

    if client:supports_method("textDocument/completion") then
      -- Applies a completion's side effects, such as an added import, when it is accepted.
      vim.lsp.completion.enable(true, client.id, ev.buf, { autotrigger = true })
    end

    if client:supports_method("textDocument/definition") then
      -- The VS Code Vim extension also maps gd to go to definition.
      vim.keymap.set(
        "n",
        "gd",
        vim.lsp.buf.definition,
        { buffer = ev.buf, desc = "Go to definition" }
      )
    end

    if client:supports_method("textDocument/inlayHint") then
      vim.keymap.set("n", "<leader>th", function()
        vim.lsp.inlay_hint.enable(
          not vim.lsp.inlay_hint.is_enabled({ bufnr = ev.buf }),
          { bufnr = ev.buf }
        )
      end, { buffer = ev.buf, desc = "Toggle inlay hints" })
    end
  end,
})
