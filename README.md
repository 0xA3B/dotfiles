# Dotfiles

This is my set of personal dotfiles managed with [chezmoi](https://www.chezmoi.io/). Feel free to
explore them for inspiration.

See the [navigation cheat sheet](docs/keybindings.html) and [keybinding guide](docs/keybindings.md)
for Vim, Neovim, VS Code, Zed, Rex and tmux.

## Set Up a Machine

On an Apple silicon Mac or a current Ubuntu or Debian system, including WSL 2, run this in a
terminal as your usual user. Linux needs sudo and curl. On WSL run it inside the distribution, with
the repository and projects on the Linux filesystem. First complete
[WSL host preparation](#wsl-host-preparation). To skip the optional Linux login keyring on WSL,
prefix the command with `DOTFILES_KEYRING=0`.

```sh
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/0xA3B/dotfiles/main/bootstrap.sh)"
```

Pass the script to `bash` as an argument, as shown. Do not pipe it into a shell. The Homebrew
installer, `sudo`, and chezmoi read their prompts from standard input, and a pipe replaces standard
input with the script.

[`bootstrap.sh`](bootstrap.sh) installs mise and enough tools to fetch the checkout. On macOS it
uses Homebrew and installs fish and zsh up front. On Linux it uses apt and the
[official mise installer](https://mise.jdx.dev/installing-mise.html). Linuxbrew is unnecessary.
`mise bootstrap` clones this repository into `~/.local/share/chezmoi` or fast-forwards the existing
checkout. On Linux the [native package list](mise.toml) installs the shells, build tools, OpenSSH
client, tmux, Vim and sandbox dependencies through apt.

Mise sets fish as the login shell and installs the project tools, including chezmoi, uv and Python.
Its [bootstrap task](mise.toml) runs `dotfiles init --apply` from the checkout. Leave the
[Secondary source](#apply-secondary-sources) URL blank if Git access is not ready or you need to
[restrict access to work files](#set-up-a-work-machine) first. The apply writes the configuration,
creates the `~/Code` directories and installs the
[shared CLI tools](managed/dot_config/mise/config.toml) through mise. macOS also uses the
[Brewfile](#homebrew).

### Machine settings

[`chezmoi init`](managed/.chezmoi.toml.tmpl) detects WSL from the Linux kernel release and records
`wsl` locally. It asks once for each independent choice. A personal WSL development server can use
the following values in `[data]`.

```toml
work_machine = false
headless = true
server = true
color_theme = "catppuccin"
```

- `headless` defaults on for WSL. It skips GUI settings and desktop setup, keeping terminal tools,
  Neovim, agent CLIs' settings and personal T3 preferences. Linux preserves the distribution's
  `~/.bashrc` and never calls a Windows VS Code launcher during setup or updates.
- `server` adds btop and duf through
  [a mise drop-in](managed/dot_config/mise/conf.d/server.toml.tmpl). It starts no services and
  changes no firewall rules, network settings or SSH listeners.
- `work_machine` selects work identity and Secondary sources independently of either role.

On an existing installation, run `chezmoi init` once to populate new fields. To change a role, use
`chezmoi edit-config`, review `chezmoi diff` and run `dotfiles apply`. Ignoring a previously managed
desktop file does not delete it or uninstall its application.

### WSL host preparation

1. Install Windows OpenSSH Client and 1Password for Windows manually. Enable the SSH agent in
   1Password under Settings → Developer. Follow
   [1Password's Windows agent setup](https://developer.1password.com/docs/ssh/agent/) to avoid
   conflicts with the Windows OpenSSH Authentication Agent.
2. Leave WSL interoperability enabled. In a WSL terminal, check that `ssh-add.exe -l` lists the
   fingerprint of your personal GitHub key.
3. Configure T3 Code Desktop and Rex Server on Windows if you use them. When Windows Rex passes
   `REX_BLOCK` to WSL and no native Rex command is available, `tmx` opens a Linux tmux session.

The [Git configuration](managed/dot_gitconfig.tmpl) routes personal GitHub SSH operations to Windows
`ssh.exe` even before cloning a repository. Other Git hosts and ordinary `ssh` commands use Linux
OpenSSH. The Windows client reads its own SSH config. Git passes it the WSL public key and GitHub
host keys. The [personal Git include](managed/dot_gitconfig-personal.tmpl) selects
`op-ssh-sign-wsl.exe` for
[1Password signing](https://developer.1password.com/docs/ssh/integrations/wsl/) only in personal
checkout directories. No private keys are copied. Approve requests on the Windows desktop when
prompted.

If Windows SSH reports bad permissions on `github-personal.pub`, check `ssh-add.exe -l` from that
same terminal. The public file only selects the key. Check that 1Password is running and offers the
matching identity before retrying. Never copy the private key into WSL.

After bootstrap, run these checks in the dotfiles checkout:

1. Run `git ls-remote git@github.com:0xA3B/dotfiles.git HEAD`. Expect a commit ID and `HEAD`.
2. Run `git verify-commit "$(git commit-tree -S -m 'Signing test' 'HEAD^{tree}')"`. Expect a good
   SSH signature for the personal identity. This creates an unreferenced commit and moves no branch.

If you install 1Password later or the Windows aliases move, run `chezmoi init --apply` from a WSL
terminal. Remote shells reuse previously discovered paths. After importing or renaming the
distribution, remove `windows_home_unc` with `chezmoi edit-config` before that command.

### Linux development tools

For agent installation and upgrades, see [Coding CLI updates](#coding-cli-updates).

Claude Code requires a working Linux sandbox. If Ubuntu blocks bubblewrap, see the
[Claude Code sandbox troubleshooting guide](https://code.claude.com/docs/en/sandbox-troubleshooting).
A sandbox that blocks the user bus also blocks keyring access. Request approval for the specific
authenticated command instead of disabling isolation across the session.

On native Linux configure a local SSH agent with the corresponding key. Git uses its standard
OpenSSH signer there.

### Store GitHub CLI credentials on Linux

This optional setup stores the GitHub CLI's OAuth credentials in [GNOME Keyring](mise.keyring.toml).
Git uses a separate SSH key. Without a working credential store, `gh` can save credentials in
plaintext. After WSL or the keyring service restarts, `gh` cannot use the stored login until you
unlock the keyring. Skip this setup on servers that must run unattended.

The bootstrap includes the keyring packages by default on WSL. To skip them, prefix the
[bootstrap command](#set-up-a-machine) with `DOTFILES_KEYRING=0`. To include them on native Linux,
prefix it with `DOTFILES_KEYRING=1`.

To add the keyring to an existing installation:

1. From the checkout, run `mise bootstrap packages apply --env keyring`.
2. Run `busctl --user list`. If the user bus is unavailable, check that you have a systemd user
   session. On WSL, follow
   [Microsoft's systemd setup guide](https://learn.microsoft.com/windows/wsl/systemd).
3. After the bus is available, run `chezmoi apply`. Open a new shell and restart running agents to
   pick up the session address.

To sign in on a new or existing installation:

1. Run `keyring-unlock` in a terminal. For a new login keyring, enter a unique nonempty password
   twice and save it in your password manager. Run `keyring-unlock` again after a restart.
2. Run `gh-login`, even if you already signed in with plaintext storage. The command checks the
   default keyring before requesting a device code. On WSL it copies the code to the Windows
   clipboard when `clip.exe` is available. Paste it only into GitHub's device login page for this
   request.
3. Run `gh auth status --active --hostname github.com`. Confirm that the account line ends in
   `(keyring)`. If it shows `hosts.yml`, run `keyring-unlock`, confirm that it prints
   `Login keyring unlocked.`, then run `gh-login` and check the status again.

`gh-login` respects your local browser setting. With no browser configured on WSL, it tries the
Windows default browser. To select a browser such as Ardia, substitute its WSL path below. Keep both
pairs of quotes so the GitHub CLI treats spaces as part of the path.

```sh
gh config set browser '"/mnt/c/Program Files/Browser/browser.exe"'
```

### Use the 1Password Automation vault

Mise installs the 1Password CLI on macOS and Linux. On Linux, first
[install the keyring](#store-github-cli-credentials-on-linux). Store the service account token once
in the unlocked GNOME login keyring. Use a service account limited to the Automation vault. Paste
the token at the hidden prompt in an interactive terminal.

```sh
keyring-unlock && secret-tool store --label='1Password Automation' service op-automation-token
```

After a restart, run `keyring-unlock` before using `opsvc`. Run `opsvc whoami` to check the service
account. Use `opsvc run -- <command>` for authorized automation. The wrapper reads the token from
Secret Service on Linux or Keychain on macOS. On macOS, store a generic password named
`op-automation-token` in Keychain Access. On hosts without a keyring, inject
`OP_SERVICE_ACCOUNT_TOKEN` at runtime. It takes precedence. Avoid putting it in startup files.
Windows 1Password still handles WSL Git authentication and signing separately.

### Checkout and updates

Linux uses `update-all` for user tools. Manage apt upgrades separately. To pick up new native
dependencies, run `mise bootstrap packages apply` in the checkout. To update a standalone mise
installation, run `mise self-update`.

On personal machines,
[chezmoi sets up the skills checkout](managed/run_onchange_before_05-skills-checkout.sh) as part of
the first apply, including when you skip `bootstrap.sh`. It clones
[0xA3B/skills](https://github.com/0xA3B/skills) into `~/Code/personal/open-source/skills` if
missing. Like the dotfiles checkout, it fetches over HTTPS and pushes over SSH. For an existing
checkout the script checks both origin URLs before adjusting them. It accepts
`https://github.com/0xA3B/skills`, `git@github.com:0xA3B/skills`, or
`ssh://git@github.com/0xA3B/skills` with an optional `.git` suffix. Case must match exactly. The
script never pulls, switches branches, or overwrites edits. A failed clone, an unexpected checkout,
or multiple fetch or push URLs stop the apply before chezmoi writes the plugin path or other
dotfiles. Fix the checkout or connection and rerun the apply.

After the apply, `bootstrap.sh` does the following:

- On desktop Macs, removes GarageBand, iMovie, and Keynote. macOS can block the removal if Terminal
  lacks App Management access in System Settings > Privacy & Security.
- Trusts the repository's mise config for future use, then installs dependencies and Git hooks with
  `mise run setup`.
- Sets the repository to push over SSH, as described below.
- On personal desktop Macs, posts a test notification, so macOS asks now whether to allow
  notifications from Script Editor, which the [update agent](#unattended-updates) uses to report
  failures.

Setup can prompt for your password through `sudo` and `chsh`. You can rerun the script after a
failure. An existing checkout must have exactly `https://github.com/0xA3B/dotfiles.git` as its
`origin` fetch URL and support a fast-forward pull. Each run reapplies the dotfiles and repeats the
test notification on personal desktop Macs.

The script clones and pulls the public repository over HTTPS, which needs no credentials, so a rerun
works before the 1Password SSH agent is set up. It sets the push URL to SSH:
`git@github.com:0xA3B/dotfiles.git` on personal machines, and
`git@github-personal:0xA3B/dotfiles.git` on work machines. On personal Macs, `~/.ssh/config` points
`github.com` at the personal key in the 1Password SSH agent. On work machines, the work source
defines the `github-personal` host alias in `~/.ssh/config.d/`. On WSL work machines, define that
alias in Windows SSH configuration too. On every machine, ssh also checks GitHub against the host
keys that GitHub publishes, kept in `~/.ssh/github_known_hosts`, so the first connection needs no
host-key prompt. Configure the SSH agent before you push.

### Change the Login Shell

The installer provides fish (the default) and zsh. For another Homebrew shell, install it first. Add
its formula to `bootstrap_formulas` in [`bootstrap.sh`](bootstrap.sh) for new Macs, because mise
sets the login shell before chezmoi installs the Brewfile.

1. In [`mise.toml`](mise.toml), set `login_shell` under `[bootstrap.user]` to the executable name,
   such as `zsh`. Mise resolves the installed path.
2. From the repository root, run `mise bootstrap user apply`.
3. Start a new login session. If tmux is running, save your work before restarting its server from
   the new session. The server reads `$SHELL` at startup.

## Install chezmoi

The normal bootstrap supplies chezmoi. For manual setup,
[install mise](https://mise.jdx.dev/installing-mise.html) and Git. On macOS, install Homebrew at
`/opt/homebrew` first. From your home directory, install the tools needed by the Modify scripts. The
following commands use Bash.

```sh
cd "$HOME"
export PATH="$HOME/.local/bin:$HOME/.local/share/mise/shims:$PATH"
mise use --global chezmoi@latest uv@latest python@3.15
```

## Bootstrap This Repo

1. Run `chezmoi init 0xA3B` to clone the public source and answer the setup questions.
2. On Linux, inspect [the apt packages](mise.toml), then run `mise bootstrap packages apply` from
   the checkout after trusting its configuration. Include `--env keyring` for GNOME Keyring.
3. If any Secondary source is active, run `mise run bootstrap` from the trusted checkout (normally
   `~/.local/share/chezmoi`). This clones missing sources before applying shared targets. Even a dry
   run of those targets needs the active checkouts.
4. If no Secondary source is active, preview the Primary source with
   `chezmoi apply --dry-run --verbose`, then run `chezmoi apply`.

Initial setup may prompt for machine-specific configuration so chezmoi can apply the right managed
state for the system.

The root `.chezmoiroot` file points chezmoi at `managed/`, keeping managed dotfiles separate from
project-local test, lint, and package-manager configuration.

## Color Theme

Each machine uses one color theme, `catppuccin` or `tokyo-night`. `chezmoi init` asks which one and
records it as `color_theme` in the machine's chezmoi config. A machine without the setting uses the
default in [`themes.toml`](managed/.chezmoidata/themes.toml), which also lists the theme name that
each tool receives.

To switch themes:

1. Run `chezmoi edit-config` and set `color_theme` under `[data]`:

   ```toml
   [data]
   color_theme = "tokyo-night"
   ```

2. If you use a Secondary source, run `dotfiles apply`. Otherwise run `chezmoi apply`.
3. Reload the programs that read their theme only at startup:
   - Open a new shell, and restart Neovim, Vim and any open coding agent sessions.
   - In Ghostty, reload the configuration with `Cmd+Shift+,`.
   - Restart the tmux server. Reloading its config leaves parts of the previous theme behind.
   - In Rex, choose **Reload Config**. If you have not used the theme in Rex before, switch to dark
     mode and run **Apply My Rex Settings** from the command palette in a local session to import
     the theme. Otherwise, select the imported theme in **Settings > Themes > Dark Mode**.
   - If `bat` warns about an unknown theme, run `bat cache --clear`. `bat` then builds a new cache.

VS Code and Zed pick up the change on their own. T3 Code also switches on its own, once for each
change of `color_theme`. If you then choose another theme in T3 Code, later applies keep your
choice. A theme that you import into T3 Code with the ID `catppuccin-mocha` or `tokyo-night`
replaces the managed theme with that ID.

Tokyo Night has no icon theme, so VS Code and Zed use the Catppuccin icons with both themes. In
light mode, the Codex app uses Catppuccin because it has no light Tokyo Night theme.

## Apply Secondary Sources

The [`dotfiles` command](managed/dot_local/bin/executable_dotfiles) uses the Primary source in
`managed/` and a separate Git checkout at `managed-<name>/` for each active Secondary source. Each
has its own chezmoi state. [ADR 0001](docs/adr/0001-secondary-sources-as-nested-repositories.md)
explains the layout.

During setup, enter a Git URL for `private` on a personal machine or `work` on a work machine. A
blank URL disables that source. To enable a source later, run `chezmoi edit-config`, set its URL
under `[data.dotfiles_sources]`, then run `dotfiles init --apply`. Initialization preserves
additional entries in that table.

For `private` URLs of the form `git@github.com:OWNER/REPO.git` or
`ssh://git@github.com/OWNER/REPO.git`, bootstrap installs GitHub SSH settings before cloning. Make
the personal GitHub key available to the 1Password SSH agent on macOS or Windows for WSL. For other
sources and URL forms, configure Git access before setup.

`dotfiles init --apply` refreshes the shared configuration and clones missing sources before
applying the Primary source, then each active Secondary source in alphabetical order. Bare
`dotfiles init` refreshes the configuration and applies only newly cloned sources. After a failed
clone, fix Git access and repeat setup. After a failed apply, fix the cause and run
`dotfiles apply`.

### Choose a Source

Run `dotfiles sources` to list the names available to `--source`. Put the flag before the command.
Positional source names are no longer accepted.

```sh
dotfiles diff
dotfiles --source private diff
dotfiles --source=work status
dotfiles --source primary edit ~/.gitconfig
dotfiles --source private update
```

Without a selector, `diff`, `status`, `apply` and `update` cover all active sources. An update pulls
every selected checkout before applying any. If a pull fails, fix it and repeat the update. Use
`dotfiles --source private init` to clone and apply just a missing private checkout without
refreshing the shared configuration.

Selection controls which source writes files. The Primary source still reads Managed overlays from
all active sources. After changing a Secondary source's contribution to a shared target, run
`dotfiles --source primary diff` and `dotfiles --source primary apply` to preview and apply it.

Commands across all sources accept `-n` or `--dry-run`, `-v` or `--verbose`, and `--force`. Use an
explicit source for individual paths and other chezmoi commands such as `add`, `edit`, `forget` and
`managed`. Scoped `init` and `update` accept only the common flags. The wrapper rejects `purge` and
overrides of the source, state or configuration.

### Set Up a Work Machine

Git ignores `managed-work/`, but tools that read the parent directory can still read its files. If a
tool must not see work content, leave the work URL blank during bootstrap. Then follow these steps
in a shell the tool does not control.

1. Run `chezmoi source-path`. The work checkout belongs beside the directory it prints, at
   `~/.local/share/chezmoi/managed-work/` by default.
2. Deny the tool read and write access to that `managed-work/` directory in its permission settings.
3. Run `chezmoi edit-config` and set `work` under `[data.dotfiles_sources]`.
4. Run `dotfiles init --apply` and confirm the tool cannot read a file in the directory from step 1.

### Use a T3 Worktree

On a personal machine, [T3 setup](t3.json) runs `mise run setup:worktree`. It runs the usual project
setup and links a Git worktree at `managed-private/` if the source is active and checked out
locally. It uses the public worktree's branch name, starting a new branch at the private checkout's
current commit or reusing an existing branch. Uncommitted changes stay in the live checkout.
Existing directories are left alone.

Set `DOTFILES_WORKTREE_SOURCES` in T3's environment to override the default with a space-separated
list of active source names. An empty value disables linking. Work machines link nothing by default.
Only opt in to `work` where tools may read the additional checkout.

Commit and merge each repository separately. By default, `dotfiles` uses chezmoi's live checkouts
even when you run it from a T3 worktree. After merging, run `dotfiles update` on each machine. To
bring in a change to private targets alone, run `dotfiles --source private update`.

When the thread settles, `mise run cleanup:worktree` removes clean worktrees created by setup and
retains their branches. It keeps independent checkouts, detached worktrees, and worktrees with
changes, untracked files or ignored files.

### Work in a Secondary Source

A secondary source uses this repository's tooling, so it has no CI or lint configuration of its own.
A secondary source must not ship a chezmoi config template (`.chezmoi.<format>.tmpl`), which would
replace the shared config; `dotfiles` refuses to run against a source that has one.

From inside `managed-<name>/`, install the `pre-commit` hook once:

```sh
uv run pre-commit install -c ../.pre-commit-config.yaml -t pre-commit
```

Before you push, run the format and lint checks. Run from inside `managed-<name>/`, these tasks
check only that checkout. The `:::` separates the two mise tasks.

```sh
mise run format:check ::: lint
```

## Modify Scripts and Overlays

Modify scripts compose Managed overlays before applying them to live settings. By default, objects
and standard TOML tables merge recursively, and arrays replace live arrays. To override these
defaults, set a path in the Modify script's [merge policy](tools/chezmoi_modify/policy.py). Use
tuples of literal keys, such as `("hooks", "SessionStart")`. Choose `"merge"` to keep local keys or
append missing array entries. Choose `"exact"` to replace a whole object, table or array. Both apply
only when the composed overlay sets the path. An empty exact container clears all its entries. TOML
inline tables replace by default. The uv Modify script matches index entries by URL.

You can append `.tmpl` to any Removal overlay filename below. A template renders in its own source.

To retire a JSON or JSONC setting in an Overlay directory, put the old key and value in a
`*.remove.json` or `*.remove.jsonc` file there. Use nested objects to select individual keys. Arrays
must match in full, including order. Check the live order before retiring a string array in Claude
or Antigravity, since both can preserve a different order on each machine. For example, to retire
`{"ui":{"theme":"dark"}}`, put that object in a Removal overlay. A local `"light"` theme and other
UI settings survive.

For a single Managed overlay, replace `.managed` in its name with `.remove`. Use
`settings.remove.jsonc` for Zed and VS Code, `settings.remove.json` for T3 Code, and
`dot_npmrc.remove` for npm. Each npm rule matches the key and the literal text after the first `=`.

To retire a Codex or uv setting, move its old key and value from the Managed overlay into a
`*.remove.toml` or `*.remove.toml.tmpl` file in the same Overlay directory. For uv, use
[`managed/dot_config/uv/uv.toml.d/`](managed/dot_config/uv/uv.toml.d/). The
[Codex Removal overlay](managed/private_dot_codex/config.toml.d/00-core.remove.toml) removes
`model_reasoning_summary = "auto"` but preserves `"concise"`. Each apply checks the rule again until
you delete it. To stop managing a key and leave its current value alone, omit the removal.

Use standard TOML tables or dotted keys to select nested settings. The Modify script removes tables
that become empty and keeps tables that were already empty. Arrays and inline tables in a Removal
overlay must match in full. If removing a nested key would make the remaining inline table match
another rule on the next apply, the script stops without writing. Choose either the whole table or
its individual keys for removal.

To delete a JSON, JSONC, or TOML setting whatever its live value, name it with an `unset__` prefix
and the value `true`, such as `{"unset__advisorModel": true}` or `unset__old_key = true`. Nest the
entry to select a nested key, as with value-matched entries, and in TOML use a standard table or
dotted key rather than an inline table. A file can't hold both `x` and `unset__x` at the same level.
npm Removal overlays always match the value.

A removal never overrides a Managed overlay from any active source. File order only affects how
Managed overlays compose.

## Coding Agents

### Coding CLI updates

On personal Macs, Linux and WSL, [mise](managed/dot_config/mise/conf.d/agents.toml.tmpl) installs
Codex (`codex`), Claude Code (`claude`) and Antigravity (`agy`). Work Macs get Codex and Claude
Code. Work Linux hosts manage their own agents. Sign in to each CLI separately.

`update-all` upgrades the agents with the other global mise tools. The default delay is three days
for releases with a known publication date. When a new model requires a newer CLI, preview the
upgrade, run it for that agent and start a new session.

```sh
mise-upgrade-now --dry-run codex
mise-upgrade-now codex
```

`mise-upgrade-now` accepts one tool name from `mise ls --global`, such as `agy`, `claude-code` or
`npm:ntn`. You can also use `claude` for `claude-code`. It runs
`mise upgrade --global --minimum-release-age 0s` for that tool within its configured version range.
The [release age override](https://mise.jdx.dev/security/release-age.html) applies only to that
invocation. Scheduled updates keep the three-day delay.

### Migrate existing CLI installations

After `chezmoi apply` finishes, open a new shell in your home directory. Run `mise which` for each
command you use, for example `mise which claude`. Run the path it prints with `--version` and
confirm it reports the expected version before retiring the old copy. Keep your account settings and
credentials.

- **Homebrew casks.** Run `brew list --cask` and uninstall only the CLI casks you have replaced. For
  example, on a personal Mac with all four installed, run
  `brew uninstall --cask codex claude-code@latest antigravity-cli 1password-cli`. Keep the `claude`
  and `1password` desktop apps. The [formula cleanup](#remove-old-homebrew-copies-of-mise-tools)
  skips casks.
- **Standalone launchers.** Move old `codex`, `claude` and `agy` launchers from `~/.local/bin` to a
  backup directory outside `PATH`. Chezmoi leaves them in place, so they can shadow mise shims.

Start a fresh shell and run `type -a codex claude agy op`. The first path for each installed command
should be under `~/.local/share/mise/`. Restart any coding tools that cached an old path.

### Agent configuration

Claude Code, Codex, and Antigravity share
[user instructions](managed/.chezmoitemplates/agents/user.md). Edit that template to change the
baseline. Work accounts omit
[personal services](managed/.chezmoitemplates/agents/personal-services.md). Only Claude has a
second, personal account on a work machine.

Before the first apply on an existing machine, prepare the following settings.

1. If a **Secondary source** has Codex settings, move them from its `.codex/config.toml` into
   `private_dot_codex/config.toml.d/` under its chezmoi source root, and ignore
   `.codex/config.toml.d` and its contents in that source. The Primary source composes that
   [Overlay directory](docs/adr/0002-primary-source-composes-overlay-directories.md) after its own.
   A source without the directory supplies no Codex settings. To give Codex instructions from a
   Secondary source, write a file under `.codex/instructions/` and load it with a SessionStart hook
   in that source's Codex Overlay directory. Keep the Primary source as the sole writer of
   `.codex/config.toml`, `.codex/AGENTS.md` and the rule files it supplies. Give additional work
   rules unique filenames. Claude registers the public GitHub marketplace for every account. Codex
   registers it only on personal machines. If a Secondary source enables those plugins for Codex at
   work, include the
   [`marketplaces.0xa3b-marketplace` table](managed/private_dot_codex/config.toml.d/20-personal.toml.tmpl)
   in that source's Codex Overlay directory.
2. If you use legacy Codex `sandbox_mode` or `sandbox_workspace_write` settings, migrate their
   restrictions to [permission profiles](https://developers.openai.com/codex/permissions/) before
   running a diff or apply. The Modify script checks the top level of the user file. Also check
   other loaded files, the selected profile and CLI flags. A legacy sandbox selection can override
   the permission profile and its filesystem and network restrictions.
3. The diff can show private values. Review it in a private terminal. If you use a Secondary source,
   run `dotfiles diff`. Otherwise run `chezmoi diff`. Save any local changes to `~/.codex/AGENTS.md`
   and `~/.gemini/AGENTS.md` you want to keep before accepting the whole-file replacements. A
   nonempty `~/.codex/AGENTS.override.md` takes precedence over the shared instructions.
4. Claude keybindings stay local. If an earlier apply installed custom Enter bindings,
   [remove the old Enter pair](docs/keybindings.md#shells-and-ai-prompts) to restore Claude's
   defaults.
5. If you use a Secondary source, run `dotfiles apply`. Otherwise run `chezmoi apply`. Restart open
   coding agent sessions.

See [Modify Scripts and Overlays](#modify-scripts-and-overlays) to retire a setting.

Each apply restores the settings Claude's overlays specify, including permission and sandbox arrays.
This removes local-only grants. For `hooks.SessionStart`, the
[Modify script](managed/.chezmoitemplates/modify_claude_settings.py) keeps local groups, including
Orca's, and appends missing groups from the overlays. To retire a managed `SessionStart` hook,
remove it from the overlay and each account's live `settings.json`.

Codex Managed overlays own every key they set. Each apply reverts a change you make to one of those
keys in the Codex app, so change the overlay instead. Unrelated keys such as `model` keep their
local values. The overlays also own the `current-workspace` network domain list, so each apply
removes domains that only the live file lists.

Claude Code and Codex use the [same review criteria](docs/agent-configuration.md#shared-permissions)
with different triggers. Each combines `shared` with its own list in
[allowed-domains.json](managed/.chezmoitemplates/agents/allowed-domains.json). Claude Code adds
GitHub for server-side auto mode. Codex adds documentation hosts and leaves GitHub unlisted so
scripts and mise downloads can trigger network review. Codex command rules also route package
changes and Git staging to review.

The [Codex shell settings](managed/private_dot_codex/config.toml.d/10-core.toml.tmpl) disable login
shells and shell snapshots for agent commands. Codex inherits the core environment and sets `PATH`
explicitly to exclude paths added by interactive mise activation. Run `mise exec -- <command>` to
put the project's tools and virtual environment first. Core inheritance omits `SSH_AUTH_SOCK` and
other shell exports. Use SSH's `IdentityAgent` for a specific host and add work-only settings in a
Secondary source. Launchers can still inject session variables.

The [Modify script](managed/private_dot_codex/modify_private_config.toml) removes broad write grants
to `~/.local/share` and `~/.local/state` in `current-workspace`. It preserves other profiles,
including an old `home-workspace` profile if present. That profile grants writes across the home
directory. Review it before selecting it.

The Codex sandbox makes `~/.local/share/mise/shims`, `~/.local/share/pnpm/bin` and
`~/.local/share/go/bin` read-only. The tools that mise runs from `~/.local/share/mise/installs`
remain writable. To retire those exceptions, move their `"read"` entries into the Codex Removal
overlay and apply again. Deleting them from the Managed overlay alone leaves the live settings in
place.

The Modify script also writes `auto_review.policy`. A
[reviewer policy](https://developers.openai.com/codex/config-reference/) replaces the built-in
security policy in Codex's reviewer prompt, so the script keeps the built-in policy and appends the
account's rules to it. Change review rules in the Claude `autoMode` settings for `~/.claude`, the
account that Codex shares. The script skips Claude's defaults and preserves the details you must
name to authorize an action, such as the package and destination for publication.

The script looks for the `codex-auto-review` policy in `~/.codex/models_cache.json`. If the cache or
policy is missing, it reads the installed CLI's policy offline with `codex debug models --bundled`.
If neither supplies a policy, the script warns and leaves `auto_review.policy` unchanged. Start
Codex to refresh the cache and apply again. An unreadable or malformed cache stops the apply.

Codex's `current-workspace` limits writes. Commands can read files outside the workspace, including
credentials. [Auto-review](https://developers.openai.com/codex/agent-approvals-security/) checks
only actions that require approval. An ordinary read can run without review. The baseline lets tools
load their own credentials because Codex enforces read denies even after escalation. Existing local
denies and restrictions from a Secondary source still apply.

On personal machines T3 Code defaults new threads to Auto. Project and thread overrides still apply.
[T3's workspace sandbox](https://github.com/pingdotgg/t3code/issues/13987) can replace Codex's
selected permission profile. Use the standalone CLI when you need that exact profile. T3 reads
Antigravity's global instructions but uses its own provider settings. Chezmoi composes Antigravity
CLI settings from `managed/private_dot_gemini/private_antigravity-cli/settings.json.d/`. Each apply
replaces the `permissions` arrays, so add lasting entries to an overlay there instead of
`~/.gemini/antigravity-cli/settings.json`. Apply leaves runtime keys such as `model`, `gcp`, and
`trustedWorkspaces` alone.

Keep portable skills under `~/.agents/skills/`. On personal machines chezmoi creates
[`~/.gemini/config/skills.json`](managed/private_dot_gemini/private_config/create_private_skills.json)
for [T3 Code discovery](https://t3.codes/docs/providers-antigravity) only when missing. If you
already have a skills manifest, check whether it lists that directory.

Claude Code and Codex use GitHub for the personal plugin marketplace. Antigravity loads plugins
directly from `~/Code/personal/open-source/skills/plugins/`, including local edits. Update the
[skills checkout](#checkout-and-updates) yourself. Chezmoi creates
[`~/.gemini/config/plugins.json`](managed/private_dot_gemini/private_config/create_private_plugins.json.tmpl)
only when missing. If you already have one, keep the checkout's absolute `plugins/` path in
`entries`.

## Homebrew

The repo manages a curated global Brewfile at
[`managed/dot_config/homebrew/Brewfile.tmpl`](managed/dot_config/homebrew/Brewfile.tmpl). The apps
in its personal block install only when `work_machine` is false. The Brewfile applies only on macOS,
and its install needs Homebrew at `/opt/homebrew/bin/brew`.

When the rendered Brewfile changes, `chezmoi apply` runs `brew bundle install --no-upgrade` through
[`run_onchange_after_10-brew-bundle.sh.tmpl`](managed/run_onchange_after_10-brew-bundle.sh.tmpl).
The install does not run `brew upgrade` on packages that are already installed, although installing
a new package can upgrade a dependency that it needs. chezmoi writes every file before it runs the
install, so a failed install leaves the dotfiles applied, and the next apply retries the install.
Removing an entry from the Brewfile leaves the package installed.

The Brewfile is intentionally limited to machine bootstrap tools, shell/editor utilities, desktop
apps, and fonts. Mise manages the portable CLI tools, Neovim and developer runtimes.

To upgrade packages, run `update-brew`, a command that `chezmoi apply` installs in `~/.local/bin`.
It runs `brew update`, `brew upgrade`, and `brew cleanup`. `brew upgrade` skips casks that Homebrew
marks `auto_updates`, which include every desktop app in the Brewfile, because those apps update
themselves. Homebrew would otherwise upgrade such an app when it falls behind, quitting it and
sometimes asking for `sudo`. The shell configs and `update-all-unattended` set
`HOMEBREW_NO_UPGRADE_AUTO_UPDATES_CASKS` to turn that off; run `brew upgrade --greedy` to upgrade
them anyway.

### Remove old Homebrew copies of mise tools

On an existing Mac, let `chezmoi apply` finish installing the mise tools. Open a new shell and run
`remove-brew-duplicates` to preview the cleanup. Review the list, then run
`remove-brew-duplicates --apply` to check again and uninstall eligible formulae.

The command considers only the formulae listed in
[`Brewfile.remove`](managed/dot_config/homebrew/Brewfile.remove). Each line names a formula and,
when different, its executable. The command runs `mise which` from your home directory and follows
symlinks. It keeps a formula if the executable is missing, resolves outside the mise install
directory, or another Homebrew package needs the formula. It leaves casks and the removed formulae’s
dependencies installed. You can rerun it after installing a missing replacement.

## Unattended Updates

On personal Linux and WSL systems, chezmoi enables `update-all.timer` in the systemd user session.
It runs only while the user session is active. It runs at noon local time and catches up on a missed
run when the timer next starts. It does not start WSL or wake the Windows host. Check
`systemctl --user list-timers update-all.timer` and `journalctl --user -u update-all.service`. Run
`systemctl --user start update-all.service` to run the upgrades now. On systems without systemd, run
`update-all` manually.

The timer upgrades global mise tools, including the coding CLIs, and uv tools. Update apt packages
and mise itself separately. No sudo or automation token is needed for the timer.

On personal desktop Macs, `chezmoi apply` installs a launchd agent that runs `update-all-unattended`
every 15 minutes. Scheduled ticks exit quietly until it is at least 12:00, today has not run yet,
the Mac is in a full wake (skipping DarkWakes), and an HTTPS reachability check succeeds. It then
records today's date in `~/.local/state/update-all/last-run` and runs `update-all` under macOS's
built-in `caffeinate -i` so the Mac does not idle-sleep mid-upgrade. `update-all` upgrades Homebrew
packages, mise tools, uv tools, and VS Code extensions, running every step even when one fails.

`update-all-unattended` sets up `PATH` and the Homebrew and mise environment, and writes the run's
output to `~/Library/Logs/update-all.log`, replacing the previous run's log. If a run fails, it
posts a notification that names the failed steps. The first notification may need you to allow
notifications from Script Editor in System Settings.
[`run_onchange_after_50-load-update-agent.sh.tmpl`](managed/run_onchange_after_50-load-update-agent.sh.tmpl)
loads the agent and reloads it when its plist changes. Work machines skip the agent,
`update-all-unattended`, and the loader script, because work tools usually need the VPN.

To force an unattended run immediately (bypassing the schedule, daily stamp, and wake/network
checks), run `update-all-unattended --force`. To unload the agent until you next log in or an apply
changes its plist, run `launchctl bootout`.

```sh
# Run an unattended update now
update-all-unattended --force
# Unload the agent
launchctl bootout "gui/$(id -u)/io.github.0xa3b.update-all"
```

## Zed

`chezmoi apply` merges the [Managed overlay](managed/dot_config/zed/settings.managed.jsonc.tmpl)
into `~/.config/zed/settings.json` and replaces `~/.config/zed/keymap.json` with the
[shared shortcuts for Zed](managed/dot_config/zed/private_keymap.json). Keep local preferences
outside the keys in the overlay. Edit the keymap in the source directory. To retire a setting, see
[Modify Scripts and Overlays](#modify-scripts-and-overlays).

Zed installs missing extensions from
[`extensions.managed.json`](managed/dot_config/zed/extensions.managed.json) at startup. To update
one, open **Extensions**, choose **Install Another Version** from its menu and select a release at
least 72 hours old. Zed
[disables automatic updates](https://zed.dev/docs/reference/all-settings#auto-update-extensions) for
each listed extension. The first install still takes the latest release. The setting does not cover
extensions you add separately or tools an extension downloads.

[Project settings](.zed/settings.json) enable additional formatters on save and map the same files
as `files.associations` in [`.vscode/settings.json`](.vscode/settings.json), each to Zed's closest
language. Oxfmt refuses chezmoi templates and the extensionless yamllint config, and Tombi refuses
TOML templates, so format on save leaves those files unchanged. ShellCheck lints the extensionless
Zsh files as Bash and reports a few style notes. In projects that use Oxlint, add `"oxlint"`
alongside `"typescript-ls"` in the language's `language_servers` list to enable safe fixes on
format.

## Neovim Plugins

[`nvim-pack-lock.json`](managed/dot_config/nvim/nvim-pack-lock.json) pins the revision of each
Neovim plugin. When an apply changes the lockfile, `chezmoi apply` checks out the revisions it names
and rebuilds the Tree-sitter parsers; run `update-nvim-plugins --sync` to do the same by hand.

Every Saturday at 9 AM Eastern, the
[Update Neovim plugins](.github/workflows/update-nvim-plugins.yml) workflow pins each plugin to its
newest commit that is at least three days old. When revisions change, the workflow checks the
plugins and parsers, then opens or updates one pull request that squash-merges after the required
checks pass. To run it sooner, select **Actions** > **Update Neovim plugins** > **Run workflow** on
`main`.

To update the plugins locally, run `update-nvim-plugins` from any directory. It applies the same
three-day cooldown, rebuilds the parsers, and copies the lockfile into the chezmoi source directory
for you to review and commit. `update-all` skips the Neovim plugins, because each update changes a
tracked file.

## License

This repository is available under the [MIT License](LICENSE).
