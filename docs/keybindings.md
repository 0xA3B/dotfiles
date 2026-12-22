# Vim-style keybindings across apps

Bookmark the [navigation cheat sheet](keybindings.html) for offline use or print it in landscape.
From the default checkout on a Mac, run `open ~/.local/share/chezmoi/docs/keybindings.html`.

**Navigation trial.** In Neovim inside Rex, `Ctrl+W Ctrl+L` focuses the editor split to the right.
`Ctrl+Cmd+L` focuses the Rex pane to the right. If a remote host runs tmux, `Ctrl+Space l` focuses
the tmux pane to the right. Each stays inside its own layout, stops at the edge and leaves pane
sizes alone.

The [adoption plan](https://github.com/0xA3B/dotfiles/issues/172) tracks the trials on both Macs and
over SSH. The current configuration covers navigation. The editing and prompt changes are proposals
for separate trials.

## Everyday keys

`+` means hold together. A space separates successive keys. A standalone uppercase letter requires
Shift. Editor sequences start in Normal mode unless marked otherwise.

| Action                              | Editor                            | Rex                           | tmux                            |
| ----------------------------------- | --------------------------------- | ----------------------------- | ------------------------------- |
| Focus left, down, up, right         | Hold Ctrl, tap `w` then `h j k l` | `Ctrl+Cmd` + `h j k l`        | `Ctrl+Space` then `h j k l`     |
| Split right / below                 | `Ctrl+W v` / `Ctrl+W s`           | `Ctrl+Cmd+V` / `Ctrl+Cmd+S`   | `Ctrl+Space v` / `Ctrl+Space s` |
| Previous / next file, tab or window | `Space [` / `Space ]`             | `Cmd+Shift+[` / `Cmd+Shift+]` | `Ctrl+Space p` / `Ctrl+Space n` |
| Alternate file / last window        | `Space b b`                       | —                             | `Ctrl+Space b`                  |
| Pick an open file / window          | `Space Space`                     | —                             | `Ctrl+Space w`                  |

For focus, choose one direction from `h j k l`. Both `Ctrl+W Ctrl+L` and `Ctrl+W l` move right. For
files, keep `[b` and `]b` for counted jumps such as `3[b`.

On Mac, `Cmd+Shift+[` and `Cmd+Shift+]` step through Rex or Ghostty tabs, VS Code editors in the
active group or T3 Code threads. With a T3 terminal focused, they step through terminals instead.

## Rex on Mac

Use Rex on its own for local panes, tabs and sessions. Keep `Ctrl+Space` free so a remote tmux needs
only one prefix. Direct Command shortcuts leave Option available for typing and shell editing.

| Action                               | Keys                                           | Source |
| ------------------------------------ | ---------------------------------------------- | ------ |
| Focus left, down, up, right          | Hold `Ctrl+Cmd` and press `h`, `j`, `k` or `l` | Trial  |
| Split right / below                  | `Ctrl+Cmd+V` / `Ctrl+Cmd+S`                    | Trial  |
| Split right / below                  | `Cmd+D` / `Cmd+Shift+D`                        | Rex    |
| Zoom / restore pane                  | `Cmd+Shift+Enter`                              | Rex    |
| Previous / next pane in order        | `Cmd+[` / `Cmd+]`                              | Rex    |
| Previous / next tab                  | `Cmd+Shift+[` / `Cmd+Shift+]`                  | Rex    |
| Back / forward through visited panes | `Cmd+Option+[` / `Cmd+Option+]`                | Rex    |
| New tab / switch session             | `Cmd+T` / `Cmd+K`                              | Rex    |
| Do nothing during the trial          | `Cmd+Enter`                                    | Trial  |

The [Rex Mac actions](https://www.superlogical.com/rex/docs/reference/mac-actions) distinguish
direction, order and history. History can cross tabs and sessions. Keep the session picker on
`Cmd+K`, even though Ghostty uses it to clear the terminal. Leave Rex's native copy mode
(`Cmd+Shift+C`) for a later trial.

Try a shell to the right of a two-split editor.

```text
Rex tab
┌─────────────────────────────┬─────────────┐
│ Neovim                      │             │
│  file A    │ file B (start) │    shell    │
└─────────────────────────────┴─────────────┘
```

`Ctrl+W Ctrl+H` focuses A. `Space ]` changes the file shown there. `Space b b` brings A back.
`Ctrl+Cmd+L` jumps straight to the shell, skipping the other editor split. Press it again to check
that focus stays there. `Ctrl+Cmd+H` returns to A. In a tmux window, the same exercise uses
`Ctrl+Space l` and `Ctrl+Space h` for the outer moves.

### Configuration

[The Rex configuration](../managed/dot_config/rex/init.lua) adds the six `Ctrl+Cmd` shortcuts
alongside Rex's built-ins. It disables wrapping for the four new focus keys. The built-in
Option-Command arrows keep their native behavior. The
[Lua handler](https://www.superlogical.com/rex/docs/customize/keyboard-shortcuts) consumes
`Cmd+Enter` during the trial so a habitual press neither splits a pane nor submits a prompt.

On Mac, chezmoi installs
[Rex's configuration](https://www.superlogical.com/rex/docs/customize/config) at
`~/.config/rex/init.lua`. Choose **Reload Config** in an open Rex session after applying changes.
Shortcuts recorded in the app take precedence over Lua. Check those first if a key behaves
differently.

### Set up Rex on a new Mac

The [Brewfile](../managed/dot_config/homebrew/Brewfile.tmpl) installs Rex, Ghostty and Fira Code
Nerd Font on both Macs. In dark mode, open the command palette in a local Rex session and run
**Apply My Rex Settings** once. The
[Lua action](https://www.superlogical.com/rex/docs/customize/actions) imports the Ghostty theme that
matches the machine's [color theme](../README.md#color-theme) and sets FiraCode Nerd Font Mono at 13
pt with font smoothing off.

The command also enables **Remote Control** so `tmx` can switch sessions. Enabling **Remote
Control** lets other Rex clients perform actions in the Mac app. Rex exposes no action for this
switch, so the command writes the Mac app's `rex.client.remoteControl` preference with `defaults`.
Reloading the config leaves your preferences alone.

If you already have the theme and font, turn on **Remote Control** directly in
[Settings > General > Client Info](https://www.superlogical.com/rex/docs/reference/mac-settings) to
avoid importing the theme again.

## Which file opens?

Suppose the file list reads A, B, C. You visit C and return to A.

| Intent         | Keys                | Result                                           |
| -------------- | ------------------- | ------------------------------------------------ |
| Next in order  | `Space ]` or `]b`   | B, even if you last visited C                    |
| Alternate      | `Space b b`         | C. Press again for A                             |
| Back / forward | `Ctrl+O` / `Ctrl+I` | An older / newer jump, possibly in the same file |
| Pick by name   | `Space Space`       | Any open file, even in another group             |

In Vim and Neovim, order follows the listed buffers. In VSCodeVim, it follows the tabs in the active
group. Both wrap. An alternate belongs to the current window or group. Without an alternate,
`Space b b` leaves the current file open. Keep `gt` and `gT` native. In Vim they change tab pages,
which hold whole layouts.

In [Zed](../managed/dot_config/zed/private_keymap.json), `Space [` and `Space ]` step through tabs
in the active pane. `Space b b` switches to the alternate file and `Space Space` opens the tab
switcher for that pane. `Ctrl+W v` splits right and `Ctrl+W s` splits down.

## Repeating navigation

Choose the motion according to what you know about the destination.

- **Scan until you recognize a file.** In Vim and Neovim on Mac, hold Option and tap `[` for the
  previous buffer or `]` for the next. This requires the terminal to send Alt in a form the editor
  recognizes. In VS Code, hold `Cmd+Shift` instead to stay in the active group. In all four editors,
  you can always tap Space before each bracket.
- **Jump a known distance.** Type `3[b` to go back three buffers or `3]b` to go forward three. Vim
  and Neovim make a single buffer change. Three separate steps leave the intermediate file as the
  alternate.
- **Compare two files.** After `3[b` in Vim or Neovim, press `Space b b` to return to the starting
  file. Press it again to return to the destination. This uses the native `Ctrl+^` command, which
  remains available as `Ctrl+6` on many keyboards.
- **Compare tabs in VS Code.** `Space b b` toggles the two most recently used editors in the active
  group. VSCodeVim repeats the tab command for a count, so the alternate after `3[b` can be the last
  intermediate tab. Pick the destination directly when you need to toggle back to the start.
- **Cross editor splits.** Hold Control and tap `w l w l` to move right twice. Each move still needs
  its own `w`. For a known distance, use `2 Ctrl+W Ctrl+L`. Releasing Control before the direction
  also works. Release it before `v` or `s` to split.

Defer shortcuts for repeating diagnostics, Git changes and quickfix entries until those lists see
enough use to warrant them.

## Proposed editor vocabulary

**Deferred.** The table describes the intended editing behavior. During the navigation trial, `di`
and `da` still discard deleted text and `Y` still yanks the whole line.

Vim, Neovim, VSCodeVim and Zed share the same keys for equivalent features. Plain Vim stays
plugin-free. Where a feature is absent, leave its keys alone. For example, plain Vim keeps its
native `[d` and `]d` commands. Reserve shared keys across projects. Check project mappings against
both leaders, since both currently resolve to Space.

| Keys                                         | Meaning                                                          |
| -------------------------------------------- | ---------------------------------------------------------------- |
| `h j k l`, `w b e`, `0 ^ $`, `gg G`, `H M L` | Native Vim motions                                               |
| `Esc` or Insert-mode `jj`                    | Return to Normal mode                                            |
| `d c y` + motion or text object              | Delete, change or yank with normal register behavior             |
| `yy` / `Y`                                   | Yank line / yank to end of line                                  |
| `Space o` / `Space O`                        | Add a blank line below / above and stay on the original line     |
| `/`, `?`, `n`, `N`, `Space n`                | Search forward, backward, repeat, reverse, clear highlights      |
| `Space e`, `Space s f`, `Space s .`          | Explorer, find file, recent files                                |
| `Space /`, `Space s w`, `Space s b`          | Project text, word under cursor, lines in this buffer            |
| `Space s d`, `Space s s`                     | Find diagnostics, document symbols                               |
| `Space s h`, `Space s k`, `Space s r`        | Help, keybindings, resume search                                 |
| `[d` / `]d`, `[c` / `]c`                     | Previous / next diagnostic or change. Diff mode owns changes     |
| `gd`, `K`, `gO`                              | Definition, hover, document symbols where supported              |
| `grn`, `gra`, `grr`, `gri`, `grt`            | Rename, code action, references, implementation, type definition |
| `Space f`                                    | Format the document or Visual selection                          |
| `ys`, `ds`, `cs`, Visual `S`                 | Add, delete, change or wrap a selection with a surround          |
| `Space h` then one of `s r p b d`            | Stage, reset or preview a hunk, blame line, diff against index   |
| `Space t h`, `Space q`                       | Toggle inlay hints, send diagnostics to the location list        |

Use Space for actions and brackets to step through lists. `Space s b` searches **inside** a buffer.
`Space Space` searches **among** buffers. Leave save, close and quit with their native safeguards.

In Neovim's text picker, letters filter and `Ctrl+J` / `Ctrl+K` move down / up. In the completion
menu, `Tab` / `Shift+Tab` select next / previous and Enter accepts the selected item. These keys
stay local to the menu so they cannot steal terminal input.

## Terminals and nested sessions

Use tmux over SSH or as the multiplexer inside Ghostty. Each `Ctrl+Space` command targets tmux
regardless of the foreground process. Never infer the target from a process name such as `ssh`.

- **tmux.** After the prefix, `c` creates a window, `1`–`9` select by index, `;` returns to the last
  pane, `z` toggles zoom and `S` lists sessions. Keep `[` for copy mode and `]` for paste, so
  previous and next window use `p` and `n`. In copy mode, use `v` to select, `Ctrl+V` for a
  rectangle and `y` to copy. A remote yank need only reach the remote tmux buffer. While zoomed, the
  focused pane fills the window. Use `Ctrl+Space z` to restore the layout before moving.
- **Repeating tmux moves.** Press `Ctrl+Space` once, release both keys, then tap `l j k h` to tour
  four panes or `n n p p` to cycle windows. Each of these six keys restarts a 500 ms timer. While it
  runs, tmux takes those keys even if you meant to type in the focused program. Pause before typing
  one of them. After the timer expires, prefix the next move again. Splitting, zooming and picking a
  window always require a fresh prefix. Arrow keys and Delete also require a fresh prefix so shell
  history and word movement still work immediately after switching panes.
- **SSH.** With tmux on one end, use one prefix. With this keymap on both ends,
  `Ctrl+Space Ctrl+Space l` sends the prefix through to the inner session and focuses right there.
  If the Mac intercepts Control-Space, check input-source shortcuts. `Ctrl+@` can substitute when
  the terminal sends the same NUL byte.
- **Neovim terminal.** The child owns `Ctrl+W` until you leave Terminal mode with `Ctrl+\ Ctrl+N` or
  the existing double Esc shortcut.

## Mac app shortcuts

Keep Command shortcuts in the host app. The editor and tmux prefixes also work without Command or
Option. Leave text fields, browser previews, menus and permission dialogs under host control.

| Host                           | Shortcut                       | Action                         |
| ------------------------------ | ------------------------------ | ------------------------------ |
| Ghostty                        | `Cmd+Option` with an arrow key | Focus a Ghostty split directly |
| Ghostty or focused T3 terminal | `Cmd+D` / `Cmd+Shift+D`        | Split side by side / stack     |
| VS Code and T3 Code            | `Cmd+P` / `Cmd+Shift+F`        | File picker / project search   |
| T3 Code                        | `F6` / `Shift+F6`              | Next / previous focus region   |
| T3 Code outside terminals      | `Cmd+[` / `Cmd+]`              | Back / forward in history      |
| T3 Code outside terminals      | `Cmd+K`                        | Command palette                |

The [Ghostty configuration](../managed/dot_config/ghostty/config.tmpl) leaves `Ctrl+Cmd` with
`h j k l` unbound. Those aliases remain an option for a later trial. In
[T3 Code](https://github.com/pingdotgg/t3code/blob/main/packages/shared/src/keybindings.ts), the
same split shortcuts control diff and dictation outside a terminal. Keep those focus conditions. In
VS Code, the mappings for `Space [`, `Space ]`, `[b`, `]b` and `Ctrl+W` sequences apply in VSCodeVim
Normal mode. In an integrated terminal, `Ctrl+W` must reach the running program.

## Shells and AI prompts

Claude Code keybindings stay local so integrations such as Orca can install their own shortcuts.
After Ghostty reloads, `Cmd+Enter` returns to its default fullscreen toggle on macOS. Existing
Claude bindings still make `Enter` insert a newline until you remove them.

To restore Claude's defaults, remove only `"enter": "chat:newline"` and
`"meta+enter": "chat:submit"` from the `Chat` bindings in `~/.claude/keybindings.json` and, on work
machines, in `~/.claude-personal/keybindings.json`. Delete the `Chat` block if that leaves it empty.

The [tmux configuration](../managed/dot_config/tmux/tmux.conf.tmpl) enables extended keys so
[Claude Code can recognize Shift+Enter](https://code.claude.com/docs/en/terminal-config) in Ghostty.
After applying, reload tmux with `Ctrl+Space` then `R`, detach, reattach and restart Claude Code.
Test on a disposable draft. Verify that `Shift+Enter` inserts a newline and `Enter` sends. `Ctrl+J`
also inserts a newline.

**Deferred.** The following shortcuts are candidates for a later trial.

Keep typing literal, including spaces and `jj`. In fish, zsh, Claude Code chat and the Codex CLI
composer, use **`Ctrl+X Ctrl+E`** for a long edit in the configured editor. Save and exit to review
the draft. Only a separate action should run or send it. Keep `Ctrl+G` as an editor shortcut in the
two AI CLIs and available for cancellation in shells.

| Main input       | Enter                | Send          | Status                        |
| ---------------- | -------------------- | ------------- | ----------------------------- |
| fish / zsh       | Run complete command | Enter         | Keep                          |
| Claude Code chat | Local setting        | Local setting | Unmanaged                     |
| Codex CLI        | Newline              | `Alt+Enter`   | Trial required                |
| T3 Code          | Newline              | `Cmd+Enter`   | Choose “Cmd + Enter always”   |
| Codex desktop    | Newline              | `Cmd+Enter`   | Core overlay sets `cmdAlways` |

In Codex CLI, test `Alt+Enter` directly and inside tmux. Over SSH or in an integrated terminal, test
`Ctrl+X s` as a portable send alternative. If neither works, keep Codex CLI's existing Enter
behavior. Keep queue, steer, interrupt, completion and approval separate from ordinary draft
submission.

## Migration notes

Trial each group independently. Start with navigation and leave shell and CLI settings in place.

1. **Navigation (active).** The [bracket trial](https://github.com/0xA3B/dotfiles/issues/173)
   replaces Normal-mode `Ctrl+P` and `Ctrl+N` with `Space [` and `Space ]`. Insert-mode completion
   stays unchanged. [Rex](../managed/dot_config/rex/init.lua) drops `Ctrl+Cmd+P` and `Ctrl+Cmd+N` in
   favor of its built-in `Cmd+Shift+[` and `Cmd+Shift+]`. It still consumes `Cmd+Enter`.
   [Vim and Neovim](../managed/dot_config/vim/keymaps.vim) share the buffer remaps. Both use native
   split navigation.
   [VSCodeVim](<../managed/private_Library/private_Application Support/private_Code/User/settings.managed.jsonc.tmpl>)
   uses Normal-mode mappings to keep focus inside the editor grid and split right or down.
   [tmux](../managed/dot_config/tmux/tmux.conf.tmpl) marks the six navigation keys as repeatable for
   500 ms. Try 750 ms only if diagonal moves regularly time out. The old bar and minus splits remain
   available. Release Control after the tmux prefix. The old prefixed `Ctrl+P` and `Ctrl+N` aliases
   are gone, along with unprefixed Alt moves, automatic resizing and Alt+Tab overrides. Test with a
   fresh server to avoid bindings left behind by an older config.
2. **Editing (deferred).** Keep [Vim](../managed/dot_vimrc.tmpl),
   [Neovim](../managed/dot_config/nvim/plugin), VSCodeVim and Zed aligned. Retire the duplicate
   `Space s g` in favor of `Space /`. Restore VSCodeVim Normal-mode `Ctrl+A` and `Ctrl+F` for
   increment and page forward. Restoring ordinary `di` and `da` updates the system clipboard on
   text-object deletes when the shared clipboard is enabled. Use `"_diw` to delete a word without
   replacing the last yank. In [Zed](../managed/dot_config/zed/private_keymap.json), remove the
   `d d` binding along with `d i` and `d a`. It only stops `dd` from waiting a second for those
   sequences, and it drops counts, so `3dd` deletes one line. Change `Y` from `yy` to `y$` alongside
   the other register changes.
3. **Drafts (deferred).** Bind fish's `edit_command_buffer` and zsh's `edit-command-line`. Keep
   fish's `Ctrl+J` for forward-character and both shells' fzf shortcuts. Keep the
   [Claude Code external editor shortcuts](https://code.claude.com/docs/en/keybindings). For
   [Codex CLI](https://developers.openai.com/codex/config-reference/), trial
   `tui.keymap.composer.submit`, `tui.keymap.editor.insert_newline` and
   `tui.keymap.global.open_external_editor` together. The
   [core Codex overlay](../managed/private_dot_codex/config.toml.d/10-core.toml.tmpl) already sets a
   desktop preference. It does not configure the CLI. Use
   [T3 Code's settings](https://github.com/pingdotgg/t3code/blob/main/docs/user/keybindings.md) for
   its send preference. The dotfiles install T3 Code but do not manage its bindings.

## Trial checks

- Open eight files in one editor. Type `Space ] Space ] Space [`. Check that you end up one file
  ahead. Note any reversed moves or missed Space presses. Jump back three files with `3[b` and
  toggle four times with `Space b b`. Check which two files alternate.
- In Vim and Neovim inside Rex, hold Option and tap `]`, `]`, then `[`. Repeat inside tmux. Check
  that you end up one buffer ahead in the same pane, tab and tmux window.
- With three editor splits in a row, start at the left edge. Hold Control and tap `w l w l`. Return
  with `2 Ctrl+W h`. Check that the same split has focus as when you started.
- In tmux, try two quick moves after one prefix, then pause a second and resume with a fresh prefix.
  Check whether tmux captures any letters you intended to type.
- In Rex, hold `Ctrl+Cmd` and test `v`, `s`, all four directions and each outer edge. Hold
  `Cmd+Shift` and tap `]` then `[`. Check that you return to the starting tab and that the editor
  buffer stays the same. With a disposable input, verify `Cmd+Enter` has no effect, plain Enter
  still reaches the terminal and `Cmd+Shift+Enter` still zooms.
- In each editor, repeat the [split walkthrough](#rex-on-mac). Check both outer edges. Change a line
  without saving, switch files and return with `Space b b`. The edit must survive. Jump within one
  file and check that `Ctrl+O` returns to the previous location.
- Repeat inside tmux locally and over SSH. Check that pane dimensions stay fixed. In a shell,
  `Ctrl+W` still edits the line. In the Neovim picker, `Ctrl+J` still changes the selection.
- In T3 Code, switch threads with `Cmd+Shift+]`. Focus one of two terminals and repeat
  `Cmd+Shift+]`. Only the terminal must change the second time. In VS Code, cycling a tab must leave
  the active group unchanged.
- In the later prompt trial, type `jj`, insert a newline, edit externally and return. Verify the
  text remains unsent. Check modifier delivery with a key inspector before exercising submit. Repeat
  with a running turn and an open menu to catch shortcuts that queue, steer or confirm unexpectedly.
