#!/bin/sh
# Set up a new Mac: install Homebrew and the bootstrap tools, set the login shell, apply these
# dotfiles, remove unused preinstalled apps, and set up the repository for development.
#
# Run it in Terminal with:
#
#   /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/0xA3B/dotfiles/main/bootstrap.sh)"
#
# Pass the script to bash as an argument instead of piping it in. The Homebrew installer, sudo,
# and chezmoi prompt on standard input, which a pipe would replace with the script itself.
#
# Rerunning fast-forwards the existing checkout and reapplies the dotfiles.
set -eu

github_user=0xA3B
brew=/opt/homebrew/bin/brew
source_dir="${HOME}/.local/share/chezmoi"
# Mise sets the login shell before chezmoi installs the Brewfile. Install both choices up front.
bootstrap_formulas="mise chezmoi fish zsh"

log() {
  printf '==> %s\n' "$*"
}

die() {
  printf 'bootstrap: %s\n' "$*" >&2
  exit 1
}

[ "$(uname -s)" = Darwin ] || die "this script supports macOS only"
[ "$(uname -m)" = arm64 ] || die "this script supports Apple silicon Macs only"

if [ -x "${brew}" ]; then
  log "Homebrew is installed"
else
  log "Installing Homebrew"
  /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
  [ -x "${brew}" ] || die "Homebrew is still missing at ${brew} after its installer ran"
fi
eval "$("${brew}" shellenv)"

for formula in ${bootstrap_formulas}; do
  if brew list --formula "${formula}" >/dev/null 2>&1; then
    log "${formula} is installed"
  else
    log "Installing ${formula}"
    brew install "${formula}"
  fi
done

# A broken machine-wide tool must not block the apply that fixes its config. The bootstrap
# task restores the normal config directory before chezmoi runs the machine-wide install.
log "Bootstrapping the dotfiles"
MISE_CONFIG_DIR=/dev/null mise bootstrap --from "https://github.com/${github_user}/dotfiles.git" \
  --from-dir "${source_dir}" --update --only user,tools,task --raw

# Remove the Apple apps that macOS preinstalls and these machines don't use. macOS can block the
# removal if Terminal lacks App Management access in System Settings > Privacy & Security.
for app in GarageBand iMovie Keynote; do
  app_path="/Applications/${app}.app"
  if [ ! -d "${app_path}" ]; then
    log "${app} is not installed"
    continue
  fi
  log "Removing ${app}"
  sudo rm -rf "${app_path}" \
    || log "Could not remove ${app}; allow Terminal App Management access and rerun this script"
done

# --from trusts the checkout only for that run. Trust it for subsequent development tasks.
log "Setting up the dotfiles repository"
mise trust "${source_dir}"
mise -C "${source_dir}" run setup

work_machine=$(chezmoi execute-template '{{ .work_machine }}')

# Keep fetching the public repository over HTTPS, which needs no credentials, so a rerun can pull
# before the 1Password SSH agent is set up. Push over SSH with the personal key. On work machines,
# the work source defines a github-personal host alias that selects that key.
if [ "${work_machine}" = true ]; then
  github_host=github-personal
else
  github_host=github.com
fi
push_url="git@${github_host}:${github_user}/dotfiles.git"
if [ "$(git -C "${source_dir}" remote get-url --push origin)" = "${push_url}" ]; then
  log "The dotfiles push to ${push_url}"
else
  log "Pushing the dotfiles to ${push_url}"
  git -C "${source_dir}" remote set-url --push origin "${push_url}"
fi

# The update agent on personal Macs reports failures through notifications, which macOS attributes
# to Script Editor and asks once to allow. Post one now so the request appears while you are here.
if [ "${work_machine}" != true ]; then
  log "Posting a test notification; allow notifications from Script Editor if macOS asks"
  osascript -e 'display notification "update-all posts its failures like this." with title "update-all"' \
    || log "Could not post the test notification"
fi

log "Done. Open a new terminal window to load the shell configuration."
log "Turn on the 1Password SSH agent before you push the dotfiles."
