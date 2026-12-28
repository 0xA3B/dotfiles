# Dotfiles

This is my set of personal dotfiles managed with [chezmoi](https://www.chezmoi.io/). Feel free to
explore them for inspiration.

See the [navigation cheat sheet](docs/keybindings.html) and [keybinding guide](docs/keybindings.md)
for Vim, Neovim, VS Code, Zed, Rex and tmux.

## Set Up a New Mac

On a new Apple silicon Mac, run the bootstrap script in Terminal:

```sh
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/0xA3B/dotfiles/main/bootstrap.sh)"
```

Pass the script to `bash` as an argument, as shown. Do not pipe it into a shell. The Homebrew
installer, `sudo`, and chezmoi read their prompts from standard input, and a pipe replaces standard
input with the script.

[`bootstrap.sh`](bootstrap.sh) installs Homebrew and the formulas in `bootstrap_formulas` (mise,
chezmoi, fish and zsh). It runs `mise bootstrap` to clone this repository into
`~/.local/share/chezmoi` or fast-forward an existing checkout. Mise registers the selected login
shell in `/etc/shells`, makes it the login shell and installs the repository's tools.

Mise then starts the [bootstrap task](mise.toml), which runs `chezmoi apply --init` with the
project's Python and uv on `PATH` for the Modify scripts. The apply installs the packages in the
[Brewfile](#homebrew) and the machine-wide mise tools, creates the `~/Code` directories, writes
`~/.ssh/config` and sets the managed macOS user defaults.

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

- Removes GarageBand, iMovie, and Keynote. macOS can block the removal if Terminal lacks App
  Management access in System Settings > Privacy & Security.
- Trusts the repository's mise config for future use, then installs dependencies and Git hooks with
  `mise run setup`.
- Sets the repository to push over SSH, as described below.
- On personal Macs, posts a test notification, so macOS asks now whether to allow notifications from
  Script Editor, which the [update agent](#unattended-updates) uses to report failures.

Setup can prompt for your password through `sudo` and `chsh`. You can rerun the script after a
failure. An existing checkout must have exactly `https://github.com/0xA3B/dotfiles.git` as its
`origin` fetch URL and support a fast-forward pull. Each run reapplies the dotfiles and repeats the
test notification on personal Macs.

The script clones and pulls the public repository over HTTPS, which needs no credentials, so a rerun
works before the 1Password SSH agent is set up. It sets the push URL to SSH:
`git@github.com:0xA3B/dotfiles.git` on personal Macs, and `git@github-personal:0xA3B/dotfiles.git`
on work machines. On personal Macs, `~/.ssh/config` points `github.com` at the personal key in the
1Password SSH agent. On work machines, the work source defines the `github-personal` host alias in
`~/.ssh/config.d/`. On every machine, ssh also checks GitHub against the host keys that GitHub
publishes, kept in `~/.ssh/github_known_hosts`, so the first connection asks no questions. Turn on
the 1Password SSH agent before you push.

### Change the Login Shell

The installer provides Homebrew fish (the default) and zsh. For another Homebrew shell, install it
first. Add its formula to `bootstrap_formulas` in [`bootstrap.sh`](bootstrap.sh) for new Macs,
because mise sets the login shell before chezmoi installs the Brewfile.

1. In [`mise.toml`](mise.toml), set `login_shell` under `[bootstrap.user]` to the shell's path, such
   as `/opt/homebrew/bin/zsh`.
2. From the repository root, run `mise bootstrap user apply`.
3. Start a new login session. If tmux is running, save your work before restarting its server from
   the new session. The server reads `$SHELL` at startup.

## Install chezmoi

chezmoi is a standalone tool written in Go. On macOS, the simplest install is:

```sh
brew install chezmoi
```

Other package-manager and binary install options are available in the official docs:

- [Install chezmoi](https://www.chezmoi.io/install/)

## Bootstrap This Repo

To set up a machine without the bootstrap script, install chezmoi as described in
[Install chezmoi](#install-chezmoi), then follow these steps. The repository's modify scripts run
through [uv](https://docs.astral.sh/uv/) during `chezmoi apply`, so install uv first, for example
with `brew install uv`.

Initialize the default chezmoi source directory from GitHub:

```sh
chezmoi init 0xA3B
chezmoi apply --dry-run --verbose
chezmoi apply
```

If setting up a new machine directly from the hosted repo:

```sh
chezmoi init --apply 0xA3B
```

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

A machine can also apply secondary sources: separate, private chezmoi source repositories checked
out at `managed-<name>/` in this repository. The `dotfiles` command applies this repository first
and then each secondary source.
[ADR 0001](docs/adr/0001-secondary-sources-as-nested-repositories.md) records the design.

`dotfiles` also runs through uv, installed as described in
[Bootstrap This Repo](#bootstrap-this-repo).

If you answer yes to "Is this a work machine?" during `chezmoi init`, it also asks for the work
source's Git URL. An empty answer configures no work source. To set the URL later, run
`chezmoi edit-config` and set `work` under `[data.dotfiles_sources]`.

After `chezmoi apply` installs `~/.local/bin/dotfiles`, apply the secondary sources. If a tool on
the machine must not read work content, follow [Set Up a Work Machine](#set-up-a-work-machine)
instead of the next two commands. Otherwise, run:

```sh
~/.local/bin/dotfiles init
~/.local/bin/dotfiles apply
```

`dotfiles init` reruns `chezmoi init`, which prompts for settings added since the last run. Then it
clones and applies each missing Secondary source. It skips existing checkouts. Run `dotfiles apply`
after cloning so the Primary source can compose the new overlays into shared targets. If an apply
fails, fix the cause and rerun `dotfiles apply`.

After setup, use `dotfiles update`, `dotfiles apply`, `dotfiles diff`, and `dotfiles status` to act
on every source. `dotfiles update` pulls all sources before applying any, so the Primary source
reads the latest overlays. If a pull fails, fix the error and rerun the update. Plain `chezmoi`
applies only the Primary source, including overlays it reads from active Secondary sources. To run a
chezmoi command against one Secondary source, use `dotfiles <name> <chezmoi arguments>`, such as
`dotfiles work diff`. The aggregate verbs accept only the flags `-n`, `--dry-run`, `-v`,
`--verbose`, and `--force`; to pass other arguments, use plain `chezmoi` for this repository or
`dotfiles <name>` for a Secondary source.

### Set Up a Work Machine

The work source's checkout is inside this repository, so a tool that reads this repository can also
read `managed-work/`. Git ignores the checkout, which keeps it out of commits, but Git does not
control what such a tool reads. If a tool on the machine must not read work content, such as a
coding agent that uses this repository as its working directory, set up the machine in this order:

1. Use the tool's own permission settings to deny it read and write access to
   `~/.local/share/chezmoi/managed-work/`.
2. Run `~/.local/bin/dotfiles init` in a shell that the tool does not control. If `chezmoi init`
   prompts for the work source's Git URL, enter it.
3. Run `~/.local/bin/dotfiles apply` in the same shell to apply the shared targets.
4. Confirm that the tool cannot read a file under `~/.local/share/chezmoi/managed-work/`.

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
[skills checkout](#set-up-a-new-mac) yourself. Chezmoi creates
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
install, so a failed install leaves the dotfiles applied, and the next apply retries the install. If
you remove an entry from the Brewfile, the package stays installed until you run `brew uninstall`
for it.

The Brewfile is intentionally limited to machine bootstrap tools, shell/editor utilities, desktop
apps, and fonts. Developer runtimes are managed by mise.

To upgrade packages, run `update-brew`, a command that `chezmoi apply` installs in `~/.local/bin`.
It runs `brew update`, `brew upgrade`, and `brew cleanup`. `brew upgrade` skips casks that Homebrew
marks `auto_updates`, which include every desktop app in the Brewfile, because those apps update
themselves. Homebrew would otherwise upgrade such an app when it falls behind, quitting it and
sometimes asking for `sudo`. The shell configs and `update-all-unattended` set
`HOMEBREW_NO_UPGRADE_AUTO_UPDATES_CASKS` to turn that off; run `brew upgrade --greedy` to upgrade
them anyway.

## Unattended Updates

On personal Macs, `chezmoi apply` installs a launchd agent that runs `update-all-unattended` every
15 minutes. Scheduled ticks exit quietly until it is at least 12:00, today has not run yet, the Mac
is in a full wake (skipping DarkWakes), and an HTTPS reachability check succeeds. It then records
today's date in `~/.local/state/update-all/last-run` and runs `update-all` under macOS's built-in
`caffeinate -i` so the Mac does not idle-sleep mid-upgrade. `update-all` upgrades Homebrew packages,
mise tools, uv tools, and VS Code extensions, running every step even when one fails.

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
