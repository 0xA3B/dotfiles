# Base shell environment shared across interactive and non-interactive zsh
# sessions.

# Keep shims ahead of system utilities and behind local wrappers.
if [[ -d $HOME/.local/share/mise/shims && :$PATH: != *":$HOME/.local/share/mise/shims:"* ]]; then
  path=("$HOME/.local/share/mise/shims" $path)
fi

if [[ -z ${EDITOR+x} ]]; then
  export EDITOR="vim"
  command -v nvim >/dev/null 2>&1 && export EDITOR="nvim"
fi

if [[ -z ${VISUAL+x} ]]; then
  export VISUAL="$EDITOR"
  # command -v code >/dev/null 2>&1 && export VISUAL="code --wait"
fi

export XDG_CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
export XDG_DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
export XDG_STATE_HOME="${XDG_STATE_HOME:-$HOME/.local/state}"
export XDG_CACHE_HOME="${XDG_CACHE_HOME:-$HOME/.cache}"

# Remote shells can miss systemd's session environment. Preserve an inherited bus.
if [[ -z ${XDG_RUNTIME_DIR+x} ]]; then
  if [[ -d /run/user/$UID && -O /run/user/$UID ]]; then
    export XDG_RUNTIME_DIR="/run/user/$UID"
  else
    # Keep pnpm lock files out of /tmp on macOS.
    export XDG_RUNTIME_DIR="$XDG_STATE_HOME/run"
    [[ -d $XDG_RUNTIME_DIR ]] || mkdir -p -m 700 "$XDG_RUNTIME_DIR"
  fi
fi
if [[ -z ${DBUS_SESSION_BUS_ADDRESS+x} && -S $XDG_RUNTIME_DIR/bus ]]; then
  export DBUS_SESSION_BUS_ADDRESS="unix:path=$XDG_RUNTIME_DIR/bus"
fi

# Move-to-front keeps ~/.local/bin ahead of Homebrew in inherited PATHs so
# shims there take precedence over system and Homebrew binaries.
if [[ -d $HOME/.local/bin ]]; then
  path=("$HOME/.local/bin" ${path:#$HOME/.local/bin})
fi

export PNPM_HOME="$XDG_DATA_HOME/pnpm"
case ":$PATH:" in
  *":$PNPM_HOME/bin:"*) ;;
  *) path=("$PNPM_HOME/bin" $path) ;;
esac

export GOPATH="$XDG_DATA_HOME/go"
export GOBIN="$GOPATH/bin"
case ":$PATH:" in
  *":$GOBIN:"*) ;;
  *) path+=("$GOBIN") ;;
esac
