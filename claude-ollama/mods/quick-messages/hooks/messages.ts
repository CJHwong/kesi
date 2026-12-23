import type { QuickMessage, QuickStyle } from '../types'

// One digit key per message.
export const MAX_MESSAGES = 9
// In terminal cells, with the ↵ mark. A boxed column is 36: less 2 of padding
// and 3 of "1: ", 31 are left.
const MAX_LABEL_CELLS: Record<QuickStyle, number> = { compact: 26, boxed: 31 }
// Chinese, Japanese, Korean, full-width forms and emoji take two cells each.
const WIDE_CHARACTER =
  /[\u1100-\u115F\u2E80-\uA4CF\uAC00-\uD7A3\uF900-\uFAFF\uFE30-\uFE6F\uFF00-\uFF60\uFFE0-\uFFE6]|[\u{20000}-\u{3FFFD}]|\p{Emoji_Presentation}/u
// Drawn dim after a message that waits for Enter.
export const ENTER_MARK = ' ↵'
const REPEATS_BEFORE_OFFER = 3
const MAX_OFFER_LENGTH = 60
const FILL_FLAG = /^--fill(\s+|$)/

export const USAGE = [
  '/quick add <message>          save a message that sends at once',
  '/quick add --fill <message>   save a message that waits for your Enter',
  '/quick edit <number> <text>   change a message, keep its key and name',
  '/quick move <from> <to>       change the key of a message',
  '/quick remove <number>        delete a message',
  '/quick name <number> <name>   set the short name shown above the prompt',
  '/quick style compact|boxed    change how the messages look',
  '/quick list                   show the full text of each message',
].join('\n')

// The person's own list, grouped by use: reply to Claude, check status, ship.
// Approvals wait for Enter, so one stray key cannot approve anything.
export const STARTER_MESSAGES: QuickMessage[] = [
  { text: 'Yes, please.', needsEnter: true },
  { text: 'Looks good, go ahead.', needsEnter: true },
  { text: 'Go with your suggestion.', needsEnter: true },
  { text: 'Anything else?', needsEnter: false },
  { text: '/show-status', needsEnter: false },
  { text: 'Please commit and push.', needsEnter: true },
]

// Looked up by text, so a list saved before names existed gets them too.
const STARTER_NAMES: Record<string, string> = {
  'Yes, please.': 'yes',
  'Looks good, go ahead.': 'go',
  'Where are we on this?': 'status?',
  'Anything else?': 'else?',
  '/show-status': 'status',
  'Please commit and push.': 'ship',
  'Go with your suggestion.': 'agreed',
}

export type Change = { messages: QuickMessage[]; reply: string }

export type SlashCommand = { command: string; args: string }

export function parseSlashCommand(text: string): SlashCommand | null {
  // A path such as /tmp/notes is not a command: its name has a second slash.
  const [, command, args = ''] =
    /^\/([\w:-]+)(?:\s+([\s\S]*))?$/.exec(text) ?? []

  return command === undefined ? null : { command, args }
}

function cellsOf(text: string): number {
  return [...text].reduce(
    (cells, character) => cells + (WIDE_CHARACTER.test(character) ? 2 : 1),
    0,
  )
}

export function fitCells(text: string, limit: number): string {
  if (cellsOf(text) <= limit) {
    return text
  }

  const kept = [...text]

  while (cellsOf(kept.join('')) > limit - 1) {
    kept.pop()
  }

  return `${kept.join('').trimEnd()}…`
}

// The boxed style has room for the message itself; compact shows short names.
export function labelOf(message: QuickMessage, style: QuickStyle): string {
  const shortName = message.name ?? STARTER_NAMES[message.text]
  const shown = style === 'compact' ? (shortName ?? message.text) : message.text
  const markCells = message.needsEnter ? ENTER_MARK.length : 0

  return fitCells(shown.replace(/\s+/g, ' '), MAX_LABEL_CELLS[style] - markCells)
}

export function describe(messages: QuickMessage[]): string {
  if (messages.length === 0) {
    return `No quick messages saved.\n${USAGE}`
  }

  return messages
    .map((message, index) => {
      const suffix = message.needsEnter ? '  (waits for Enter)' : ''

      return `${index + 1}: ${message.text}${suffix}`
    })
    .join('\n')
}

function parseMessage(argument: string): QuickMessage {
  const text = argument.replace(FILL_FLAG, '').trim()
  // The engine refuses to submit text that begins with a slash.
  const isPath = text.startsWith('/') && parseSlashCommand(text) === null

  return { text, needsEnter: FILL_FLAG.test(argument) || isPath }
}

export function add(messages: QuickMessage[], argument: string): Change {
  const message = parseMessage(argument)

  if (message.text === '') {
    return { messages, reply: `Nothing to add.\n${USAGE}` }
  }

  if (messages.length >= MAX_MESSAGES) {
    return {
      messages,
      reply: `The list is full (${MAX_MESSAGES}). Remove a message first.`,
    }
  }

  const added = [...messages, message]

  return { messages: added, reply: `Added.\n${describe(added)}` }
}

// The index a typed number names, or -1.
function indexOf(messages: QuickMessage[], number: string): number {
  const position = /^\d+$/.test(number) ? Number(number) : 0

  return position <= messages.length ? position - 1 : -1
}

function noSuchNumber(messages: QuickMessage[], number: string): Change {
  return {
    messages,
    reply: `No message has the number "${number}".\n${describe(messages)}`,
  }
}

function splitFirstWord(text: string): [string, string] {
  const [, first = '', rest = ''] = /^(\S*)\s*([\s\S]*)$/.exec(text) ?? []

  return [first, rest]
}

function remove(messages: QuickMessage[], argument: string): Change {
  const target = indexOf(messages, argument)
  const removed = messages[target]

  if (removed === undefined) {
    return noSuchNumber(messages, argument)
  }

  const kept = messages.filter((_, index) => index !== target)

  return {
    messages: kept,
    reply: `Removed "${removed.text}".\n${describe(kept)}`,
  }
}

function rename(messages: QuickMessage[], argument: string): Change {
  const [number, name] = splitFirstWord(argument)
  const target = indexOf(messages, number)

  if (target < 0) {
    return noSuchNumber(messages, number)
  }

  const renamed = messages.map((message, index) =>
    index === target ? { ...message, name: name.trim() || undefined } : message,
  )

  return { messages: renamed, reply: `Renamed.\n${describe(renamed)}` }
}

function edit(messages: QuickMessage[], argument: string): Change {
  const [number, newText] = splitFirstWord(argument)
  const target = indexOf(messages, number)
  const { text, needsEnter } = parseMessage(newText)

  if (target < 0) {
    return noSuchNumber(messages, number)
  }

  if (text === '') {
    return { messages, reply: `No new text for ${number}.\n${USAGE}` }
  }

  // An edit never turns off the wait: that would arm a one-key approval.
  const edited = messages.map((message, index) =>
    index === target
      ? { ...message, text, needsEnter: message.needsEnter || needsEnter }
      : message,
  )

  return { messages: edited, reply: `Edited.\n${describe(edited)}` }
}

function move(messages: QuickMessage[], argument: string): Change {
  const [from, to] = splitFirstWord(argument)
  const source = indexOf(messages, from)
  const destination = indexOf(messages, to)
  const moving = messages[source]

  if (moving === undefined) {
    return noSuchNumber(messages, from)
  }

  if (destination < 0) {
    return noSuchNumber(messages, to)
  }

  const moved = messages.filter((_, index) => index !== source)
  moved.splice(destination, 0, moving)

  return { messages: moved, reply: `Moved.\n${describe(moved)}` }
}

// How often this text was typed. A long one is never offered, so it is not
// kept: a pasted log would otherwise stay in memory for the whole session.
export function countRepeat(
  timesSent: Map<string, number>,
  text: string,
): number {
  if (text.length > MAX_OFFER_LENGTH || text.includes('\n')) {
    return 0
  }

  const key = text.toLowerCase()
  const count = (timesSent.get(key) ?? 0) + 1
  timesSent.set(key, count)

  return count
}

// Worth a key: typed often, and not on the row already.
export function isWorthSaving(
  messages: QuickMessage[],
  text: string,
  timesSent: number,
): boolean {
  const isSaved = messages.some(
    message => message.text.toLowerCase() === text.toLowerCase(),
  )

  // Exactly, not at least: an ignored offer does not come back.
  return (
    timesSent === REPEATS_BEFORE_OFFER &&
    !isSaved &&
    messages.length < MAX_MESSAGES
  )
}

export function applyCommand(messages: QuickMessage[], args: string): Change {
  const [action, argument] = splitFirstWord(args.trim())

  switch (action) {
    case 'add':
      return add(messages, argument)
    case 'remove':
      return remove(messages, argument)
    case 'edit':
      return edit(messages, argument)
    case 'move':
      return move(messages, argument)
    case 'name':
      return rename(messages, argument)
    case 'list':
    case '':
      return { messages, reply: describe(messages) }
    default:
      return { messages, reply: `Unknown action "${action}".\n${USAGE}` }
  }
}
