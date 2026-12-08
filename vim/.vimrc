" Vim configuration. Built-in features only. No plugins, no network.

set nocompatible
syntax enable
filetype plugin indent on

" ---------------------------------------------------------------- appearance
set number relativenumber   " relative numbers make d3j / 5k countable
set cursorline
set signcolumn=number       " the gutter does not shift the text sideways
set showcmd
set laststatus=2
set statusline=%<%f\ %h%m%r%=%y\ %{&fileencoding}\ %-10.(%l,%c%V%)\ %P
set ruler
set scrolloff=5             " keep context above and below the cursor
set sidescrolloff=8
set display=lastline
set list
set listchars=tab:>-,trail:·,nbsp:+
set termguicolors
set background=dark

" ------------------------------------------------------------------- editing
set backspace=indent,eol,start
set expandtab
set tabstop=4 shiftwidth=4 softtabstop=4
set shiftround              " indent snaps to a multiple of shiftwidth
set autoindent smartindent
set formatoptions+=j        " drop the comment leader when I join lines
set nojoinspaces
set virtualedit=block       " visual block selects past the end of a line
set clipboard=unnamed       " y and p use the macOS clipboard
set mouse=a
set ttymouse=sgr            " mouse works past column 223
set splitbelow splitright
set hidden                  " switch away from a modified buffer without saving

" ----------------------------------------------------------------- searching
set incsearch hlsearch
set ignorecase smartcase    " a capital letter in the pattern turns case on
set wrapscan
if executable('rg')
  set grepprg=rg\ --vimgrep\ --smart-case
  set grepformat=%f:%l:%c:%m
endif

" ---------------------------------------------------- file finding and menus
set path+=**                " :find matches any depth under the project root
set wildmenu
set wildmode=longest:full,full
set wildignorecase
set wildignore+=*.pyc,*.o,*.so,*.class,.git/**,node_modules/**,__pycache__/**
set wildignore+=*.jpg,*.png,*.gif,*.pdf,*.zip,.venv/**,venv/**,dist/**,build/**
set completeopt=menuone,longest,preview
set omnifunc=syntaxcomplete#Complete

" --------------------------------------------------------------- persistence
" A new machine has no ~/.vim/undo yet, and vim does not create it.
if !isdirectory(expand('~/.vim/undo'))
  call mkdir(expand('~/.vim/undo'), 'p', 0700)
endif
set undofile
set undodir=~/.vim/undo//   " // stores the full path, so names never collide
set undolevels=2000
set nobackup nowritebackup
set directory=~/.vim/undo//
set history=1000
set updatetime=300          " swap and CursorHold fire without a long pause
set autoread                " reload a file another process changed
set confirm                 " ask instead of failing on an unsaved buffer

" Return to the last cursor position when I reopen a file.
autocmd BufReadPost * if line("'\"") > 0 && line("'\"") <= line("$") | exe "normal! g`\"" | endif

" --------------------------------------------------------------- diagnostics
set showmatch
set matchtime=2
packadd! matchit            " % jumps between if/endif and open/close tags

" ---------------------------------------------------------------- file types
autocmd FileType go         setlocal noexpandtab tabstop=4 shiftwidth=4
autocmd FileType make       setlocal noexpandtab
autocmd FileType python     setlocal shiftwidth=4 tabstop=4
autocmd FileType yaml,yml   setlocal shiftwidth=2 tabstop=2 softtabstop=2
autocmd FileType json,html,css,scss setlocal shiftwidth=2 tabstop=2 softtabstop=2
autocmd FileType javascript,typescript,typescriptreact,javascriptreact setlocal shiftwidth=2 tabstop=2 softtabstop=2
autocmd FileType markdown   setlocal wrap linebreak nolist spell spelllang=en_us
autocmd FileType gitcommit  setlocal spell textwidth=72

" Strip trailing whitespace on write, except where it carries meaning.
autocmd BufWritePre * if &filetype !~# 'markdown\|diff' | let s:view = winsaveview() | keeppatterns %s/\s\+$//e | call winrestview(s:view) | endif

" -------------------------------------------------------------------- keymap
let mapleader = " "

nnoremap <leader><space> :nohlsearch<CR>
nnoremap <leader>f :find 
nnoremap <leader>b :buffer 
nnoremap <leader>g :grep! 
nnoremap <leader>w :write<CR>
nnoremap <leader>s :source ~/.vimrc<CR>
nnoremap <leader>e :edit ~/.vimrc<CR>

" Walk the quickfix list after a :grep.
nnoremap <leader>c :copen<CR>
nnoremap ]q :cnext<CR>
nnoremap [q :cprevious<CR>

" Move between splits without the <C-w> prefix.
nnoremap <C-h> <C-w>h
nnoremap <C-j> <C-w>j
nnoremap <C-k> <C-w>k
nnoremap <C-l> <C-w>l

" Keep the selection after an indent shift.
vnoremap < <gv
vnoremap > >gv

" Move the selected lines up or down.
vnoremap J :m '>+1<CR>gv=gv
vnoremap K :m '<-2<CR>gv=gv

" j and k walk screen lines, unless I gave a count.
nnoremap <expr> j v:count ? 'j' : 'gj'
nnoremap <expr> k v:count ? 'k' : 'gk'

" Center the match after a search jump.
nnoremap n nzzzv
nnoremap N Nzzzv

" Write a file that needs root.
cnoremap w!! w !sudo tee % >/dev/null
