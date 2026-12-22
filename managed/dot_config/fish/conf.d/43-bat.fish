if status is-interactive; and command -q bat
    set -gx MANPAGER "sh -c 'col -bx | bat -l man -p'"
    alias cat "bat --paging=never"
end
