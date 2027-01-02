# Base shell environment shared across interactive and non-interactive fish
# sessions.

# Remote commands need shims even without interactive mise activation.
if test -d "$HOME/.local/share/mise/shims"
    fish_add_path --prepend --path "$HOME/.local/share/mise/shims"
end

if not set -q EDITOR
    set -gx EDITOR vim
    command -q nvim; and set -gx EDITOR nvim
end

if not set -q VISUAL
    set -gx VISUAL $EDITOR
    # command -q code; and set -gx VISUAL code --wait
end

set -q XDG_CONFIG_HOME; or set -gx XDG_CONFIG_HOME "$HOME/.config"
set -q XDG_DATA_HOME; or set -gx XDG_DATA_HOME "$HOME/.local/share"
set -q XDG_STATE_HOME; or set -gx XDG_STATE_HOME "$HOME/.local/state"
set -q XDG_CACHE_HOME; or set -gx XDG_CACHE_HOME "$HOME/.cache"

# Remote shells can miss systemd's session environment. Preserve an inherited bus.
if not set -q XDG_RUNTIME_DIR
    set -l runtime /run/user/(id -u)
    if test -d "$runtime"; and test -O "$runtime"
        set -gx XDG_RUNTIME_DIR "$runtime"
    else
        # Keep pnpm lock files out of /tmp on macOS.
        set -gx XDG_RUNTIME_DIR "$XDG_STATE_HOME/run"
        test -d "$XDG_RUNTIME_DIR"; or mkdir -p -m 700 "$XDG_RUNTIME_DIR"
    end
end
if not set -q DBUS_SESSION_BUS_ADDRESS; and test -S "$XDG_RUNTIME_DIR/bus"
    set -gx DBUS_SESSION_BUS_ADDRESS "unix:path=$XDG_RUNTIME_DIR/bus"
end

# --move keeps ~/.local/bin ahead of Homebrew in inherited PATHs so shims there
# take precedence over system and Homebrew binaries.
fish_add_path --move --prepend --path "$HOME/.local/bin"

set -gx PNPM_HOME "$XDG_DATA_HOME/pnpm"
contains -- "$PNPM_HOME/bin" $PATH; or set -p PATH "$PNPM_HOME/bin"

set -gx GOPATH "$XDG_DATA_HOME/go"
set -gx GOBIN "$GOPATH/bin"
contains -- "$GOBIN" $PATH; or set -a PATH "$GOBIN"
