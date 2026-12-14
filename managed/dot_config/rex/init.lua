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

-- Import once from the command palette. Rex assigns each imported theme a local ID.
rex.action({
  name = "setup_mocha",
  title = "Set Up Catppuccin Mocha and Fira Code",
  run = function()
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
