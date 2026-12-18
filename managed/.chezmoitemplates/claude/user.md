{{- template "agents/user.md" . }}
## Command execution

- Before each Bash command, a SessionStart hook applies mise's environment for the command's
  starting directory, so run mise-managed tools directly. Edits to mise config take effect on the
  next command. After a `cd` inside the same command line, run tools with `mise exec --`. The hook
  skips untrusted mise configs without a warning. If a tool resolves to an unexpected version, check
  `mise trust --show`, and ask the user before trusting a config. Changes to shell configuration or
  the launching environment reach the Bash tool only in a new session.
- The sandbox blocks commit signing, SSH remotes, and the credentials or system services that
  `opsvc`, `aws`, and `codex` need. When a Bash call runs a Git commit, rebase, merge, cherry-pick,
  revert, tag, am, fetch, pull, push, clone, ls-remote, or submodule command, a `gh pr checkout` or
  `gh repo clone`, or any `opsvc`, `aws`, or `codex` command, set `dangerouslyDisableSandbox: true`
  on the call. For other Git and `gh` commands, leave `dangerouslyDisableSandbox` unset.
- The sandbox also blocks writes to `.git/config`, and a Git command that writes it can apply part
  of its change before it fails with `could not lock config file`. When a Bash call creates a branch
  that tracks a remote branch, such as `git switch -c <branch> origin/main`, or renames, deletes, or
  sets the upstream of a branch, set `dangerouslyDisableSandbox: true` on the call. If such a
  command already ran sandboxed, check `git branch --show-current` and `git status` before you
  continue.
- If Git fails with `Permission denied (publickey)`, `Host key verification failed`,
  `1Password: Operation not permitted`, or a `sandbox proxy` error, or any tool fails with
  `x509: OSStatus -26276`, the call ran inside the sandbox. Rerun it with
  `dangerouslyDisableSandbox: true` instead of diagnosing the tool.
- Inside the sandbox, `diff` fails with `Operation not permitted` when an input is a process
  substitution (`<(…)`) or `-`. Write each input to a file under `$TMPDIR` and diff the files.
- Commands outside the sandbox expand `$TMPDIR` to a different directory than sandboxed commands do.
  To hand a file between the two, write it under the working directory in a Git-ignored location
  instead of `$TMPDIR`.
