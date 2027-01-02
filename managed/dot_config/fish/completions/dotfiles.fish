function __dotfiles_position
    set -l words (commandline -opc)
    set -e words[1]
    switch "$words[1]"
        case ''
            echo start
        case --source
            switch (count $words)
                case 1
                    echo name
                case 2
                    echo scoped
                case '*'
                    echo arguments
            end
        case '--source=*'
            if test (count $words) -eq 1
                echo scoped
            else
                echo arguments
            end
        case '*'
            echo "$words[1]"
    end
end

complete -c dotfiles -f
complete -c dotfiles -n 'contains -- (__dotfiles_position) start name' -l source -r -a '(command dotfiles sources 2>/dev/null)'
complete -c dotfiles -n 'test (__dotfiles_position) = start' -s h -l help
complete -c dotfiles -n 'test (__dotfiles_position) = start' -a sources
complete -c dotfiles -n 'contains -- (__dotfiles_position) start scoped' -a 'init update apply diff status'
complete -c dotfiles -n 'test (__dotfiles_position) = scoped' -a 'add edit forget managed source-path target-path'
complete -c dotfiles -n 'test (__dotfiles_position) = init' -l apply
complete -c dotfiles -n 'test (__dotfiles_position) = arguments' -F
set -l flags 'contains -- (__dotfiles_position) init update apply diff status arguments'
complete -c dotfiles -n "$flags" -s n -l dry-run
complete -c dotfiles -n "$flags" -s v -l verbose
complete -c dotfiles -n "$flags" -l force
