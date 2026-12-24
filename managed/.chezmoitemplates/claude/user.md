{{- template "agents/user.md" . }}
## Command execution

- Each Bash call sources `claude-env.bash`, which applies mise for the starting directory and
  suppresses mise diagnostics. Run mise-managed tools directly. After a `cd` in the same call, use
  `mise exec --`. If a version is unexpected, check `mise trust --show`. Changes to the launching
  environment take effect in a new session.
- Run commands covered by `sandbox.excludedCommands` in separate Bash calls, including signing, SSH,
  credential access, nested agents and local daemons. If the sandbox blocks required access, request
  `dangerouslyDisableSandbox: true` for that call alone. Keep routine Git and `gh` calls sandboxed.
- When Git needs to write `.git/config`, set `dangerouslyDisableSandbox: true` on the first call.
  This includes creating a tracking branch, renaming or deleting a branch, setting its upstream and
  editing remotes. If such a call ran sandboxed, check `git branch -vv` and `git status` before
  continuing. Git can partially succeed before it fails to lock the config.
- If sandboxed `diff` rejects process substitution or standard input, write the inputs to temporary
  files under `$TMPDIR` and compare those. To pass a non-secret file across the sandbox boundary,
  use a Git-ignored path under `.local/` because `$TMPDIR` can differ between calls.
