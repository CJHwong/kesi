import { expect, test } from 'claude-code/testing'

import { actsIn, madeIn, merge } from '../hooks/ledger'
import type { Made } from '../types'

const PLACE = { cwd: '/u/me/app', home: '/u/me' }
const marks = (command: string, all: Made[] = []) =>
  actsIn('Bash', { command }, PLACE, all).map(({ mark, what }) => `${mark} ${what}`.trim())
const made = (command: string) =>
  madeIn('Bash', { command }, PLACE).map(({ kind, name }) => `${kind} ${name}`)

test('an act is named by its command, also behind cd, ssh and git -C', () => {
  expect(marks('cd x && git push -u origin main 2>&1 | tail -3')).toEqual(['PUSHED x origin main'])
  expect(marks('git -C /x push origin --delete old')).toEqual(['DELETED remote branch origin old'])
  expect(marks('gh pr merge 7 --rebase')).toEqual(['MERGED PR 7'])
  expect(marks('gh pr comment 7 --body "all good"')).toEqual(['SENT comment 7'])
  expect(marks('A=1 sudo /bin/rm -r build; trash old.txt')).toEqual(['DELETED build', 'TRASHED old.txt'])
  expect(marks("ssh box 'orb delete vm-1; ls'")).toEqual(['DELETED VM vm-1 (remote)'])
  expect(marks('ssh box "rm /srv/a"')).toEqual(['DELETED /srv/a (remote)'])
  expect(marks('git branch -D a b')).toEqual(['DELETED branch a b'])
  expect(marks('for f in a b; do rm old.txt; done')).toEqual(['DELETED old.txt'])
  expect(actsIn('SendMessage', { to: 'worker' }, PLACE)).toEqual([{ mark: 'SENT', what: 'message to worker' }])
})

test('a heredoc for a remote shell is remote to its end, and no further', () => {
  const command = "ssh box 'bash -s' <<'EOF'\nrm /srv/big.zst\nEOF\ngit push"

  expect(marks(command)).toEqual(['DELETED /srv/big.zst (remote)', 'PUSHED app'])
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
  expect(marks('rm "$F"')).toEqual(['DELETED $F'])
  expect(marks('rm ~/spare/a', spare)).toEqual([])
  expect(marks('rm ~/spare/a ~/other', spare)).toEqual(['DELETED ~/spare/a ~/other'])
})
