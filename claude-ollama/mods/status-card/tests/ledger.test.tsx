import { expect, test } from 'claude-code/testing'

import { actsIn, madeIn, merge, wasRefused } from '../hooks/ledger'
import type { Made } from '../types'

const PLACE = { cwd: '/u/me/app', home: '/u/me' }
const marks = (command: string, all: Made[] = []) =>
  actsIn('Bash', { command }, PLACE, all).map(({ mark, what }) => `${mark} ${what}`.trim())
const trashing = (command: string) => actsIn('Bash', { command }, { ...PLACE, isRmTrash: true })
const made = (command: string) =>
  madeIn('Bash', { command }, PLACE).map(({ kind, name }) => `${kind} ${name}`)

test('an act is named by its command, also behind cd, ssh and git -C', () => {
  expect(marks('cd x && git push -u origin main 2>&1 | tail -3')).toEqual(['Pushed x to main'])
  expect(marks('git -C /x push origin --delete old')).toEqual(['Deleted remote branch old'])
  expect(marks('gh pr merge 7 --rebase')).toEqual(['Merged PR 7'])
  expect(marks('gh pr comment 7 --body "all good"')).toEqual(['Sent comment 7'])
  expect(marks('A=1 sudo /bin/rm -r build; trash old.txt')).toEqual(['Deleted ~/app/build', 'To Trash ~/app/old.txt'])
  expect(marks("ssh box 'orb delete vm-1; ls'")).toEqual(['Deleted VM vm-1 on another machine'])
  expect(marks('ssh box "rm /srv/a"')).toEqual(['Deleted /srv/a on another machine'])
  expect(marks('git branch -D a b')).toEqual(['Deleted branch a, b'])
  expect(marks('for f in a b; do rm old.txt; done')).toEqual(['Deleted ~/app/old.txt'])
  expect(actsIn('SendMessage', { to: 'worker' }, PLACE)).toEqual([{ mark: 'Sent', what: 'message to worker', names: [] }])
})

test('a heredoc for a remote shell is remote to its end, and no further', () => {
  const command = "ssh box 'bash -s' <<'EOF'\nrm /srv/big.zst\nEOF\ngit push"

  expect(marks(command)).toEqual(['Deleted /srv/big.zst on another machine', 'Pushed app'])
})

test('words that only look like an act are left out', () => {
  expect(marks('git push --dry-run')).toEqual([])
  expect(marks('echo "a; rm x"')).toEqual([])
  expect(marks('git commit -m "now git push && rm it"')).toEqual([])
  expect(marks("cat > run.py <<'EOF'\nrm old\nEOF\nls")).toEqual([])
  expect(marks('git log --grep push; git status; ls rm; git branch -a')).toEqual([])
  expect(actsIn('Read', { file_path: '/x/rm' }, PLACE)).toEqual([])
})

test('what is made outside the project is listed, the work itself is not', () => {
  expect(made('git worktree add -b fix ../app-fix origin/main')).toEqual([
    'branch fix',
    'worktree /u/me/app-fix',
  ])
  expect(made('mkdir -p src/new /tmp/work ~/spare')).toEqual(['folder /tmp/work', 'folder /u/me/spare'])
  expect(made('cd /tmp && echo x > notes.txt 2>/dev/null')).toEqual(['file /tmp/notes.txt'])
  expect(made('git switch -c feat/x')).toEqual(['branch feat/x'])
  expect(made('mkdir "$DIR"; ls > /dev/null 2>&1; node -e "x => /y"')).toEqual([])
  expect(made("ssh box 'mkdir /srv/new'")).toEqual([])
  expect(madeIn('Write', { file_path: '/u/me/app/a.ts' }, PLACE)).toEqual([])
  expect(madeIn('Write', { file_path: '/tmp/a.ts' }, PLACE)).toHaveLength(1)
})

test('scratch is listed once, by its first folder; a file elsewhere is work', () => {
  const files = ['/tmp/work/a.py', '/tmp/work/deep/b.py', '/u/me/other/c.ts']
  const all = files.reduce<Made[]>((known, file_path) => merge(known, madeIn('Write', { file_path }, PLACE)), [])

  expect(all).toEqual([{ kind: 'folder', name: '/tmp/work' }])
})

test('tidying up is no news', () => {
  const spare = madeIn('Bash', { command: 'mkdir ~/spare' }, PLACE)

  expect(marks('cd /tmp/work && rm a.log; trash /tmp/$X')).toEqual([])
  expect(marks('trash "$F"')).toEqual([])
  expect(marks('rm "$F"')).toEqual(['Deleted $F'])
  expect(marks('rm ~/spare/a', spare)).toEqual([])
  expect(marks('rm ~/spare/a ~/other', spare)).toEqual(['Deleted 2 items from 2 folders'])
})

test('a push reads as a sentence', () => {
  expect(marks('git push -q origin HEAD:fix/a')).toEqual(['Pushed app to fix/a'])
  expect(marks('git push --force-with-lease origin +a b')).toEqual(['Pushed app to a, b'])
  expect(marks('git push upstream main')).toEqual(['Pushed app to main on upstream'])
  expect(marks('git push origin HEAD')).toEqual(['Pushed app'])
})

test('many things are counted, and named apart', () => {
  expect(actsIn('Bash', { command: 'cd ~/old && rm a.txt b.txt ./c' }, PLACE)).toEqual([
    { mark: 'Deleted', what: '3 items from ~/old', names: ['a.txt', 'b.txt', 'c'] },
  ])
  expect(actsIn('Bash', { command: 'rm ~/x/a /srv/b *.log' }, PLACE)).toEqual([
    { mark: 'Deleted', what: '3 items from 3 folders', names: ['~/x/a', '/srv/b', '*.log'] },
  ])
  expect(actsIn('Bash', { command: 'git branch -D a b c d' }, PLACE)).toEqual([
    { mark: 'Deleted', what: '4 branches', names: ['a', 'b', 'c', 'd'] },
  ])
})

test('rm goes to the trash only where the alias works', () => {
  const marksOf = (command: string) => trashing(command).map(({ mark }) => mark)

  expect(marksOf('cd x && rm a')).toEqual(['To Trash'])
  expect(marksOf('if true; then rm a; fi')).toEqual(['To Trash'])
  expect(marksOf('/bin/rm a; sudo rm b; command rm c')).toEqual(['Deleted', 'Deleted', 'Deleted'])
  expect(marksOf("bash -c 'rm a'; ssh box 'rm b'")).toEqual(['Deleted', 'Deleted'])
  expect(marksOf('rmdir a')).toEqual(['Deleted'])
})

test('a refused command did nothing; a failed one may have', () => {
  const failed = (text: string) => wasRefused({ isError: true, text })

  expect(failed('PreToolUse:Bash hook error: blocked')).toBe(true)
  expect(failed("The user doesn't want to proceed with this tool use.")).toBe(true)
  expect(failed('Permission for this command was denied by a built-in check')).toBe(true)
  expect(failed('Exit code 1\nrm: a: Permission denied')).toBe(false)
  expect(failed('Exit code 1\nPreToolUse:Bash hook error: in a log')).toBe(false)
  expect(wasRefused({ deny: 'no' })).toBe(true)
  expect(wasRefused({ text: 'PreToolUse:Bash hook error: read from a file' })).toBe(false)
})
