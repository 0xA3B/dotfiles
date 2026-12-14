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
