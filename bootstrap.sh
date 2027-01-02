#!/bin/sh
# Bootstrap an Apple silicon Mac or Ubuntu/Debian (including WSL).
# Run in a terminal so sudo, chsh and chezmoi can read prompts:
#   /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/0xA3B/dotfiles/main/bootstrap.sh)"
# A rerun fast-forwards the checkout and reapplies the dotfiles.
set -eu

github_user=0xA3B
brew=/opt/homebrew/bin/brew
source_dir="${HOME}/.local/share/chezmoi"
# Mise sets the login shell before chezmoi installs the Brewfile. Install both choices up front.
bootstrap_formulas="mise fish zsh"

log() {
  printf '==> %s\n' "$*"
}

die() {
  printf 'bootstrap: %s\n' "$*" >&2
  exit 1
}

os=$(uname -s)
parts=user,tools,task
case "${os}" in
  Darwin)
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

    ;;
  Linux)
    # shellcheck disable=SC1091
    . /etc/os-release
    case "${ID:-}" in
      ubuntu | debian) ;;
      *) die "automatic Linux setup supports Ubuntu and Debian" ;;
    esac
    # mise --from needs git before it can read the repository package list.
    sudo apt-get update
    sudo apt-get install -y ca-certificates curl git tar xz-utils
    export PATH="${HOME}/.local/bin:${PATH}"
    if ! command -v mise >/dev/null 2>&1; then
      installer=$(curl -fsSL https://mise.run)
      /bin/sh -c "${installer}"
    fi
    parts=packages,user,tools,task
    # The login keyring requires an interactive unlock after a cold start.
    keyring=0
    if [ -n "${WSL_DISTRO_NAME:-}" ] || grep -qi microsoft /proc/sys/kernel/osrelease; then
      keyring=1
    fi
    if [ "${DOTFILES_KEYRING:-${keyring}}" = 1 ]; then
      export MISE_ENV=keyring
    fi
    ;;
  *) die "unsupported OS: ${os}" ;;
esac

# A broken machine-wide tool must not block the apply that fixes its config. The bootstrap
# task restores the normal config directory before chezmoi runs the machine-wide install.
log "Bootstrapping the dotfiles"
MISE_CONFIG_DIR=/dev/null mise bootstrap --from "https://github.com/${github_user}/dotfiles.git" \
  --from-dir "${source_dir}" --update --only "${parts}" --raw

export PATH="${HOME}/.local/bin:${HOME}/.local/share/mise/shims:${PATH}"
headless=$(chezmoi execute-template '{{ .headless }}')
if [ "${os}" = Darwin ] && [ "${headless}" = false ]; then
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
fi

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
if [ "${os}" = Darwin ] && [ "${work_machine}" != true ] && [ "${headless}" = false ]; then
  log "Posting a test notification; allow notifications from Script Editor if macOS asks"
  osascript -e 'display notification "update-all posts its failures like this." with title "update-all"' \
    || log "Could not post the test notification"
fi

log "Done. Open a new terminal window to load the shell configuration."
if [ "$(chezmoi execute-template '{{ .wsl }}')" = true ]; then
  log "Enable the 1Password SSH agent in Windows and check ssh-add.exe -l in WSL."
elif [ "${os}" = Darwin ]; then
  log "Turn on the 1Password SSH agent before you push the dotfiles."
else
  log "Configure the SSH agent for Git authentication and signing before pushing."
fi
