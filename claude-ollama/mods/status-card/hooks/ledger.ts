import type { Deed, Made } from '../types'

type Rule = { pattern: RegExp; mark: string; name?: string }
type Act = Pick<Deed, 'mark' | 'what'>

// Each pattern reads one command from its first word; group 1 is its arguments.
// A mark says what the command does. It never says that it cannot be undone.
const RULES: readonly Rule[] = [
  { pattern: /^git push\b(?=.*\s(?:--delete|-d)\b)(.*)$/, mark: 'DELETED', name: 'remote branch' },
  { pattern: /^git push\b(.*)$/, mark: 'PUSHED' },
  { pattern: /^git branch\b(?=.*\s(?:-[dD]|--delete)\b)(.*)$/, mark: 'DELETED', name: 'branch' },
  { pattern: /^git worktree remove\b(.*)$/, mark: 'DELETED', name: 'worktree' },
  { pattern: /^gh pr merge\s*(\d*)/, mark: 'MERGED', name: 'PR' },
  { pattern: /^gh pr create\b/, mark: 'OPENED', name: 'PR' },
  { pattern: /^gh issue create\b/, mark: 'OPENED', name: 'issue' },
  { pattern: /^gh (?:pr|issue) (?:comment|review)\s+(\d*)/, mark: 'SENT', name: 'comment' },
  { pattern: /^gh release create\s+(\S*)/, mark: 'RELEASED' },
  { pattern: /^(?:npm|pnpm|yarn|cargo) publish\b/, mark: 'PUBLISHED', name: 'package' },
  { pattern: /^(?:kubectl apply|helm (?:upgrade|install)|terraform apply)\b(.*)$/, mark: 'DEPLOYED' },
  { pattern: /^(?:kubectl delete|terraform destroy)\b(.*)$/, mark: 'DELETED' },
  { pattern: /^orb(?:ctl)? delete\b(.*)$/, mark: 'DELETED', name: 'VM' },
  { pattern: /^docker (?:\w+ )?(?:rm|rmi|prune)\b(.*)$/, mark: 'DELETED', name: 'docker' },
  { pattern: /^(?:rm|rmdir|unlink)\s(.*)$/, mark: 'DELETED' },
  { pattern: /^trash\s(.*)$/, mark: 'TRASHED' },
]
const PREVIEW = /\s(?:--dry-run(?:=\w+)?|--help)\b/
const SHELL = /(?:^|[\s/])(?:ssh|bash|sh|zsh)\b/
const JOINED_STREAMS = /\d*>&\d/g
const REDIRECTIONS = /\s*\d*[<>]+\s*\S+/g
const QUOTED = /'[^']*'|"[^"]*"/g
// What may stand before the command itself.
const LEAD =
  /^(?:(?:then|do|else|sudo|command|env|exec|time|nohup|!|\w+=\S*)\s+|[({]\s*|\/(?:usr\/)?bin\/)+/
// The text a shell gets as an argument: ssh host '...' or bash -c '...'.
const INNER = /^(?:ssh\b|(?:bash|sh|zsh)\s+-\w*c\b)[^'"]*(?:'([^']*)'|"([^"]*)")/

type Part = { text: string; isRemote: boolean }

function heredocWord(line: string): string | null {
  return /<<-?\s*['"]?(\w+)/.exec(line)?.[1] ?? null
}

// The lines a heredoc feeds to anything but a shell are data, not commands.
function withoutData(command: string): string {
  const kept: string[] = []
  let end: string | null = null

  for (const line of command.split('\n')) {
    if (end !== null) {
      end = line.trim() === end ? null : end
      continue
    }

    kept.push(line)
    end = SHELL.test(line) ? null : heredocWord(line)
  }

  return kept.join('\n')
}

// What stands between quotes is one word. Its separators split nothing.
function split(command: string): string[] {
  const parts = ['']
  let quote = ''

  for (const character of command) {
    const isQuote = character === '"' || character === "'"

    if (isQuote && (quote === '' || quote === character)) {
      quote = quote === '' ? character : ''
    }

    if (quote === '' && ';&|\n'.includes(character)) {
      parts.push('')
      continue
    }

    parts[parts.length - 1] += character
  }

  return parts.map(part => part.trim().replace(LEAD, '')).filter(part => part !== '')
}

function partsOf(command: string, isRemote = false): Part[] {
  let remoteUntil: string | null = null

  return split(withoutData(command).replace(JOINED_STREAMS, '')).flatMap((text): Part[] => {
    if (text === remoteUntil) {
      remoteUntil = null
    }

    const isSsh = /^ssh\b/.test(text)
    const part = { text, isRemote: isRemote || remoteUntil !== null }
    const [, single, double] = INNER.exec(text) ?? []
    const inner = single ?? double
    // The lines after `ssh host <<END` run on the other machine.
    remoteUntil = isSsh ? heredocWord(text) : remoteUntil

    return inner === undefined ? [part] : [part, ...partsOf(inner, part.isRemote || isSsh)]
  })
}

function argumentsOf(text: string): string[] {
  const words = text.replace(REDIRECTIONS, '').match(/"[^"]*"|'[^']*'|[^\s"']+/g) ?? []

  return words.map(word => word.replace(/^['"]|['"]$/g, '').replace(/^([^(]*?)\)+$/, '$1')).filter(word => !word.startsWith('-'))
}

// git -C dir push reads as git push.
function withoutFolder(text: string): string {
  return text.replace(/^git(?:\s+-[Cc]\s+\S+)+/, 'git')
}

export type Place = { cwd: string; home: string }

// Null for a name only the shell knows, such as $FILE or *.log.
function absolute(path: string, { cwd, home }: Place): string | null {
  if (path === '' || /[$*?`{[]/.test(path)) {
    return null
  }

  const full = path.replace(/^~(?=\/|$)/, home)
  const steps = (full.startsWith('/') ? full : `${cwd}/${full}`).split('/')
  const kept: string[] = []

  for (const step of steps.filter(name => name !== '' && name !== '.')) {
    if (step === '..') {
      kept.pop()
      continue
    }

    kept.push(step)
  }

  return `/${kept.join('/')}`
}

function isInside(path: string, folder: string): boolean {
  return path === folder || path.startsWith(`${folder}/`)
}

function repoOf(text: string, place: Place): string | null {
  const [, folder] = /^git\s+-C\s+(\S+)/.exec(text) ?? []

  return folder === undefined ? place.cwd : absolute(folder, place)
}

const TEMP = /^(?:\/private)?\/(?:tmp|var\/folders\/[^/]+\/[^/]+)\/[^/]+/

// Deleting scratch files, or what Claude itself made here, is no news. Something
// in the trash can come back, so a name only the shell knows is no news either.
function isTidying(mark: string, targets: string[], place: Place, made: Made[]): boolean {
  const isOwn = (target: string) => {
    const path = absolute(target, place)
    const isMade = made.some(({ kind, name }) => kind !== 'branch' && isInside(path ?? '', name))

    return TEMP.test(path ?? target) || isMade || (path === null && mark === 'TRASHED')
  }

  return targets.every(isOwn)
}

function actOf({ text, isRemote }: Part, place: Place, made: Made[]): Act | null {
  const command = withoutFolder(text)
  const rule = RULES.find(({ pattern }) => pattern.test(command))

  if (rule === undefined || PREVIEW.test(command)) {
    return null
  }

  const targets = argumentsOf(rule.pattern.exec(command)?.[1] ?? '')

  if (/^(?:rm|rmdir|unlink|trash)\b/.test(command) && isTidying(rule.mark, targets, place, made)) {
    return null
  }

  const project = rule.mark === 'PUSHED' ? (repoOf(text, place)?.split('/').at(-1) ?? '') : ''
  const what = [rule.name, project, ...targets, isRemote ? '(remote)' : '']

  return { mark: rule.mark, what: what.filter(Boolean).join(' ') }
}

// Follows cd, so that a relative name is found where the command found it.
function inEachFolder<Found>(
  command: string,
  place: Place,
  find: (part: Part, here: Place) => Found[],
): Found[] {
  let cwd = place.cwd

  return partsOf(command).flatMap(part => {
    const [, folder] = /^cd\s+(\S+)/.exec(part.text) ?? []
    cwd = folder === undefined ? cwd : (absolute(folder, { ...place, cwd }) ?? cwd)

    return find(part, { ...place, cwd })
  })
}

export function actsIn(
  tool: string,
  input: Record<string, unknown>,
  place: Place,
  made: Made[] = [],
): Act[] {
  if (tool === 'SendMessage') {
    return [{ mark: 'SENT', what: `message to ${String(input.to)}` }]
  }

  if (/^mcp__.*(?:send|post)/i.test(tool)) {
    return [{ mark: 'SENT', what: tool.split('__').slice(1).join(' ') }]
  }

  return tool === 'Bash' && typeof input.command === 'string'
    ? inEachFolder(input.command, place, (part, here) => actOf(part, here, made) ?? [])
    : []
}

function pathsIn(command: string): [Made['kind'], string][] {
  const [, worktree = ''] = /^git worktree add\b(.*)$/.exec(command) ?? []
  const [, folders = ''] = /^mkdir\s(.*)$/.exec(command) ?? []
  // Not in quotes: an arrow in a script is no redirection.
  const [, file = ''] = /(?:^|[^&\d])>{1,2}\s*([^\s<>]+)/.exec(command.replace(QUOTED, '')) ?? []
  const [tree = ''] = argumentsOf(worktree.replace(/\s-[bB]\s+\S+/, ''))

  return [
    ['worktree', tree],
    ...argumentsOf(folders).map((path): [Made['kind'], string] => ['folder', path]),
    ['file', file],
  ]
}

function madeBy(text: string, place: Place): Made[] {
  const repo = repoOf(text, place)

  if (repo === null) {
    return []
  }

  const command = withoutFolder(text)
  const [, branch = '$'] =
    /^git (?:switch|checkout|worktree add)\b.*\s-[cCbB]\s+(\S+)/.exec(command) ?? []
  const branches: Made[] = branch.includes('$') ? [] : [{ kind: 'branch', name: branch, repo }]
  const paths = pathsIn(command).flatMap(([kind, path]): Made[] => {
    const name = absolute(path, { ...place, cwd: repo })

    return name === null || name.startsWith('/dev/') ? [] : [{ kind, name }]
  })

  return [...branches, ...paths]
}

// A file is scratch only in a temporary folder: elsewhere it is work, here or in
// another project. A temporary path is listed by its first folder, whole.
function leftoverOf(made: Made, project: string): Made | null {
  const { kind, name } = made
  const [scratch] = TEMP.exec(name) ?? []

  if (kind === 'branch' || kind === 'worktree') {
    return made
  }

  if (scratch !== undefined && !isInside(name, project)) {
    return { kind: scratch === name ? kind : 'folder', name: scratch }
  }

  return kind === 'file' || isInside(name, project) ? null : made
}

export function madeIn(tool: string, input: Record<string, unknown>, place: Place): Made[] {
  const { command, file_path: path } = input
  const isWrite = tool === 'Write' && typeof path === 'string'
  const written: Made[] = isWrite ? [{ kind: 'file', name: path }] : []
  const made =
    tool === 'Bash' && typeof command === 'string'
      ? inEachFolder(command, place, (part, here) => (part.isRemote ? [] : madeBy(part.text, here)))
      : written

  return made.flatMap(one => leftoverOf(one, place.cwd) ?? [])
}

function keyOf({ kind, name, repo }: Made): string {
  return kind === 'branch' ? `branch ${repo} ${name}` : name
}

export function without(all: Made[], some: Made[]): Made[] {
  const keys = new Set(some.map(keyOf))

  return all.filter(made => !keys.has(keyOf(made)))
}

// A file in a listed folder goes with the folder, so only the folder is shown.
export function merge(known: Made[], fresh: Made[]): Made[] {
  const all = [...new Map([...known, ...fresh].map(made => [keyOf(made), made])).values()]
  const folders = all.filter(({ kind }) => kind === 'folder' || kind === 'worktree')
  const isCovered = (made: Made) =>
    made.kind !== 'branch' &&
    folders.some(({ name }) => name !== made.name && isInside(made.name, name))

  return all.filter(made => !isCovered(made))
}
