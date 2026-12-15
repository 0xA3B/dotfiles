-- Keep focus inside this tab, even when the editor has its own splits.
rex.bind("ctrl+cmd+h", "pane.focus", { direction = "left", wrap = false })
rex.bind("ctrl+cmd+j", "pane.focus", { direction = "down", wrap = false })
rex.bind("ctrl+cmd+k", "pane.focus", { direction = "up", wrap = false })
rex.bind("ctrl+cmd+l", "pane.focus", { direction = "right", wrap = false })

rex.bind("ctrl+cmd+p", "client.tab.previous")
rex.bind("ctrl+cmd+n", "client.tab.next")
rex.bind("ctrl+cmd+v", "pane.split.right")
rex.bind("ctrl+cmd+s", "pane.split.down")

-- During the navigation trial, don't split or send a prompt on Cmd+Enter.
rex.bind("cmd+enter", function()
  return true
end)

-- Rex has no client action for Remote Control. rex.exec runs on the config host,
-- so only write preferences when the Mac app is connected to its local server.
local function enable_remote_control(ctx)
  if ctx.origin ~= "palette" then
    error("Run Apply My Rex Settings from the Rex command palette.", 0)
  end
  local result, err = rex.call("client.inspect", { client_id = ctx.client_id })
  if not result then
    error(err, 0)
  end
  local client = result.client
  local info = client.info or {}
  if client.principal.kind ~= "peer" or info.kind ~= "app" or info.platform ~= "macos" then
    error("Run Apply My Rex Settings in a local Rex session on this Mac.", 0)
  end

  local write, reason = rex.exec({
    "/usr/bin/defaults",
    "write",
    "com.superlogical.rex",
    "rex.client.remoteControl",
    "-bool",
    "true",
  })
  if not write or not write.ok then
    error("Could not enable Rex Remote Control: " .. (reason or write.stderr), 0)
  end
end

-- Import once from the command palette. Rex assigns each imported theme a local ID.
rex.action({
  name = "apply_my_settings",
  title = "Apply My Rex Settings",
  description = "Enable Remote Control for tmx, import Catppuccin Mocha and set Fira Code.",
  keywords = "setup bootstrap remote control tmx catppuccin mocha fira code",
  run = function(ctx)
    enable_remote_control(ctx)
    rex.client.queue("client.theme.import", {
      path = "/Applications/Ghostty.app/Contents/Resources/ghostty/themes/Catppuccin Mocha",
    })
    rex.client.queue(
      "client.setting.terminal.typography.font",
      { value = "FiraCode Nerd Font Mono" }
    )
    rex.client.queue("client.setting.terminal.typography.size", { value = 13 })
    rex.client.queue("client.setting.terminal.advanced_fonts.smoothing", { value = false })
  end,
})
