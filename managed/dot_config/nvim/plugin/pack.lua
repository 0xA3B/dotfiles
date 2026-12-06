-- Commands behind `update-nvim-plugins`, which runs each one in its own headless Neovim because
-- vim.pack reads the lockfile once per session and a session keeps the plugin code it loaded.
--
--   :PackPin    point nvim-pack-lock.json at each plugin's newest commit past the cooldown
--   :PackSync   fetch and check out the revisions the lockfile names
--   :PackCheck  confirm the checkouts match the lockfile, then update the Tree-sitter parsers
--
-- Each command raises an error on failure; update-nvim-plugins turns that into an exit status.

-- The cooldown the other package managers here use.
local cooldown_days = 3

local lock_path = vim.fs.joinpath(vim.fn.stdpath("config"), "nvim-pack-lock.json")

local function git(path, args)
  local cmd = vim.list_extend({ "git", "-C", path }, args)
  local result = vim.system(cmd, { text = true }):wait()
  if result.code ~= 0 then
    error(("%s failed: %s"):format(table.concat(cmd, " "), vim.trim(result.stderr)), 0)
  end
  return vim.trim(result.stdout)
end

-- The plugins init.lua declares in vim.g.pack_plugins. vim.pack also lists plugins that a
-- session or a machine-local file added, which must not reach the tracked lockfile.
local function declared_plugins()
  local installed = {}
  for _, plugin in ipairs(vim.pack.get(nil, { info = false })) do
    installed[plugin.spec.name] = plugin
  end
  return vim.tbl_map(function(name)
    return installed[name]
      or error(("%s is declared in init.lua but not installed"):format(name), 0)
  end, vim.g.pack_plugins)
end

local function pin()
  local before = os.date("!%Y-%m-%dT%H:%M:%SZ", os.time() - cooldown_days * 24 * 60 * 60)
  local lock = table.concat(vim.fn.readfile(lock_path), "\n")
  local locked = vim.json.decode(lock).plugins
  local changed = 0

  for _, plugin in ipairs(declared_plugins()) do
    local name, version = plugin.spec.name, plugin.spec.version
    -- Compare against the lockfile, which can be ahead of the checkout on a machine that has
    -- applied a newer lockfile without syncing.
    local current = locked[name].rev
    if version ~= nil and type(version) ~= "string" then
      print(("%s: skipped; it follows a version range"):format(name))
    else
      git(plugin.path, { "fetch", "--quiet", "origin" })
      -- A string version is a branch here. A tag or commit has no remote branch, so it stays put.
      local ref = version and ("origin/" .. version) or "origin/HEAD"
      -- Follow first parents so the pick is a commit the branch itself pointed at, not one from
      -- a merged side branch.
      local ok, target =
        pcall(git, plugin.path, { "rev-list", "-1", "--first-parent", "--before=" .. before, ref })
      if not ok or target == "" then
        print(("%s: skipped; no commit on %s is %d days old"):format(name, ref, cooldown_days))
      elseif target == current then
        print(("%s: up to date"):format(name))
      elseif git(plugin.path, { "merge-base", current, target }) ~= current then
        -- The locked commit is newer than the cooldown allows or is off the branch.
        print(("%s: kept at %s"):format(name, current:sub(1, 8)))
      else
        local count = git(plugin.path, { "rev-list", "--count", current .. ".." .. target })
        print(
          ("%s: %s -> %s (%s commits)"):format(name, current:sub(1, 8), target:sub(1, 8), count)
        )
        lock = lock:gsub(vim.pesc(current), target)
        changed = changed + 1
      end
    end
  end

  if changed > 0 then
    vim.fn.writefile(vim.split(lock, "\n"), lock_path)
  end
  print(("%d plugins to update"):format(changed))
end

local function sync()
  local names = vim.tbl_map(function(plugin)
    return plugin.spec.name
  end, declared_plugins())
  vim.pack.update(names, { target = "lockfile", force = true })
end

local function check()
  local locked = vim.json.decode(table.concat(vim.fn.readfile(lock_path), "\n")).plugins
  for _, plugin in ipairs(declared_plugins()) do
    local name = plugin.spec.name
    if not locked[name] then
      error(("%s is not in the lockfile"):format(name), 0)
    end
    local head = git(plugin.path, { "rev-parse", "HEAD" })
    if head ~= locked[name].rev then
      error(("%s is at %s, not the locked %s"):format(name, head, locked[name].rev), 0)
    end
    locked[name] = nil
  end
  local undeclared = vim.tbl_keys(locked)
  if #undeclared > 0 then
    table.sort(undeclared)
    error(
      ("the lockfile lists plugins that init.lua does not declare: %s. Remove each with vim.pack.del()"):format(
        table.concat(undeclared, ", ")
      ),
      0
    )
  end

  -- Install the configured parsers, which plugin/treesitter.lua leaves to this command in a
  -- headless Neovim, then update the installed ones: each nvim-treesitter revision expects its
  -- own parser revisions.
  local has_treesitter, treesitter = pcall(require, "nvim-treesitter")
  if has_treesitter and vim.fn.executable("tree-sitter") == 1 then
    local installed = treesitter.install(vim.g.treesitter_parsers or {}):wait(300000)
    local updated = treesitter.update():wait(300000)
    if not (installed and updated) then
      error("some Tree-sitter parsers failed to build", 0)
    end
  end
end

vim.api.nvim_create_user_command("PackPin", pin, {
  desc = "Pin plugins to their newest commit older than the cooldown",
})
vim.api.nvim_create_user_command("PackSync", sync, {
  desc = "Check out the plugin revisions the lockfile names",
})
vim.api.nvim_create_user_command("PackCheck", check, {
  desc = "Confirm plugins match the lockfile and update the parsers",
})
