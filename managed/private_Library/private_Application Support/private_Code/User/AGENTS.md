# VS Code settings instructions

- Keep `extensions.autoUpdate` set to `off` (do not switch to `extensions.autoUpdateDelay`).
  `managed/dot_local/bin/executable_update-vscode-extensions` enforces the 72-hour release-age
  cooldown; its docstring explains why `autoUpdateDelay` is insufficient.
- When using chezmoi directives in `settings.managed.jsonc.tmpl`, do not let a `{{-` trim marker
  consume the newline after a comment line; it glues the next key onto the comment and the JSONC
  parser silently drops it. Prefer `{{- if ... }}` ... `{{- end }}` so rendered content stays on its
  own lines.
- `settings.managed.jsonc.tmpl` is excluded from JSONC formatting because it contains template
  directives. Keep it hand-formatted and verify the rendered output is valid JSONC.
