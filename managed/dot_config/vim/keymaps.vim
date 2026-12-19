" Remaps shared by Vim (~/.vimrc) and Neovim (~/.config/nvim/init.lua). Keep this file to
" Vimscript both editors run, and mirror each remap in the VS Code Vim extension settings, which
" cannot read this file.

" Set the leader before any <Leader> mapping is defined.
let g:mapleader = "\<Space>"
let g:maplocalleader = "\<Space>"

" Leave insert mode without reaching for <Esc>.
inoremap jj <Esc>

" Jump once so the alternate buffer is the starting file, even with a count.
" Neovim already provides the counted bracket mappings.
if !has('nvim-0.11')
  nnoremap <silent> [b :<C-U>execute 'bprevious' v:count1<CR>
  nnoremap <silent> ]b :<C-U>execute 'bnext' v:count1<CR>
endif
nmap <Leader>[ [b
nmap <Leader>] ]b
" Hold Option to scan when the terminal sends Alt. VS Code uses Cmd+Shift instead.
nmap <M-[> [b
nmap <M-]> ]b
nnoremap <Leader>bb <C-^>

" Clear search highlighting.
nnoremap <silent> <Leader>n :nohlsearch<CR>

" Open a line below or above and stay in normal mode.
nnoremap <Leader>o o<Esc>k
nnoremap <Leader>O O<Esc>j

" Delete a text object without overwriting the unnamed register.
nnoremap di "_di
nnoremap da "_da

" Yank the whole line. Neovim's default is y$; Vim and the VS Code Vim extension use yy.
nnoremap Y yy
