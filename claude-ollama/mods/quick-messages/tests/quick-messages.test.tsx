import { expect, mock, test } from 'claude-code/testing'
import type { On } from 'claude-code'

import { countRepeat } from '../hooks/messages'

const BAND = {
  plugin: 'quick-messages',
  component: 'AbovePrompt',
  props: {
    hasSurvey: false,
    isCollapsed: false,
    isWorking: false,
    maxRows: 10,
    bodyColumns: 120,
    scroll: { offset: 0, bodyRows: 9 },
    view: {},
  },
} as const
const START = { cwd: '/', surface: 'terminal', isInteractive: true } as const

const TYPED = {
  command: 'quick',
  origin: { kind: 'composer' },
  presentation: { isFullscreen: true, columns: 120 },
} as const

function standInForEngine(on: On) {
  const seen = { sent: [] as unknown[], filled: [] as unknown[] }
  mock.store(on)
  on('command.register', () => ({ value: { command: 'quick' } }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('prompt.submit', (_, e) => {
    seen.sent.push({ text: e.text, origin: e.origin })

    return { text: e.text }
  })
  on('prompt.fill', (_, e) => {
    seen.filled.push({ text: e.text, mode: e.mode })

    return { isFilled: true, text: e.text, cursor: e.text.length }
  })

  return seen
}

test('an instant message is sent as the person, on every surface', async ($, on) => {
  const seen = standInForEngine(on)
  await $.session.start(START)
  await $.command.run({ ...TYPED, args: 'add Where are we on this?' })

  for (const surface of ['terminal', 'desktop', 'vscode', 'mobile'] as const) {
    const ui = await $.ui.mount({ ...BAND, surface })
    await ui.press({ key: 'message-7' })
    await ui.unmount()
  }

  expect(seen.sent).toHaveLength(4)
  expect(seen.sent[0]).toMatchObject({
    text: 'Where are we on this?',
    origin: { kind: 'plugin', asUser: true },
  })
  expect(seen.filled).toHaveLength(0)
})

test('a --fill message fills the box at the cursor and sends nothing', async ($, on) => {
  const seen = standInForEngine(on)
  await $.session.start(START)
  await $.command.run({ ...TYPED, args: 'add --fill approve' })
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  await ui.press({ key: 'message-7' })

  expect(seen.filled).toEqual([{ text: 'approve', mode: 'insert' }])
  expect(seen.sent).toHaveLength(0)
  await ui.unmount()
})

test('add and remove change the row and survive a new start', async ($, on) => {
  standInForEngine(on)
  await $.session.start(START)
  await $.command.run({ ...TYPED, args: 'remove 1' })
  await $.command.run({ ...TYPED, args: 'add --fill ship the release' })
  await $.session.start(START)
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  const buttons = await ui.findAll({ type: 'Button' })

  expect(buttons).toHaveLength(6)
  expect(await ui.find({ type: 'Button', text: /ship the release ↵/ })).toBeDefined()
  expect(await ui.find({ type: 'Button', text: /yes/ })).toBeUndefined()
  await ui.unmount()
})

test('a long message has a short label and sends its full text', async ($, on) => {
  const seen = standInForEngine(on)
  const text = 'explain the consequence with numbers and a timeline'
  await $.session.start(START)
  await $.command.run({ ...TYPED, args: `add ${text}` })
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })

  expect(await ui.find({ type: 'Button', text: /timeline/ })).toBeUndefined()
  await ui.press({ key: 'message-7' })
  expect(seen.sent[0]).toMatchObject({ text })
  await ui.unmount()
})

test('bad commands change nothing and say why', async ($, on) => {
  standInForEngine(on)
  await $.session.start(START)
  const run = async (args: string) =>
    (await $.command.run({ ...TYPED, args })).text ?? ''

  expect(await run('remove 99')).toContain('No message has the number "99"')
  expect(await run('add')).toContain('Nothing to add')
  expect(await run('add --fill')).toContain('Nothing to add')
  expect(await run('rename 1')).toContain('Unknown action "rename"')
  await run('add seven')
  await run('add eight')
  await run('add nine')
  expect(await run('add ten')).toContain('The list is full (9)')
  expect(await run('list')).not.toContain('ten')
})

test('the row yields to a survey and to an agent view', async ($, on) => {
  standInForEngine(on)
  await $.session.start(START)

  for (const props of [
    { ...BAND.props, hasSurvey: true },
    { ...BAND.props, view: { agentId: 'agent-1' } },
  ]) {
    const ui = await $.ui.mount({ ...BAND, surface: 'terminal', props })
    expect(await ui.findAll({ type: 'Button' })).toHaveLength(0)
    await ui.unmount()
  }
})

test('an instant slash command runs; a path waits for Enter', async ($, on) => {
  const seen = standInForEngine(on)
  const ran: unknown[] = []
  on('command.run', (_, e) => {
    ran.push({ command: e.command, args: e.args })

    return { text: '' }
  })
  await $.session.start(START)
  await $.command.run({ ...TYPED, args: 'add /show-status open items' })
  await $.command.run({ ...TYPED, args: 'add /tmp/notes is the file' })
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  await ui.press({ key: 'message-7' })
  await ui.press({ key: 'message-8' })

  expect(ran).toEqual([{ command: 'show-status', args: 'open items' }])
  expect(seen.sent).toHaveLength(0)
  expect(seen.filled).toEqual([
    { text: '/tmp/notes is the file', mode: 'insert' },
  ])
  await ui.unmount()
})

test('the row shows short names and still sends the full text', async ($, on) => {
  const seen = standInForEngine(on)
  await $.session.start(START)
  await $.command.run({ ...TYPED, args: 'add Where are we on this?' })
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  const buttons = await ui.findAll({ type: 'Button' })

  expect(buttons).toHaveLength(7)
  expect(await ui.find({ type: 'Button', text: /status\?/ })).toBeDefined()
  expect(await ui.find({ type: 'Button', text: /Where are we/ })).toBeUndefined()
  await ui.press({ key: 'message-7' })
  expect(seen.sent[0]).toMatchObject({ text: 'Where are we on this?' })
  await ui.unmount()
})

test('a list saved before names existed still gets the short names', async ($, on) => {
  standInForEngine(on)
  await $.session.start(START)
  await $.command.run({ ...TYPED, args: 'add --fill Yes, please.' })
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })

  expect(await ui.find({ type: 'Button', text: /Yes, please/ })).toBeUndefined()
  await ui.unmount()
})

test('a message can be named, and an empty name restores the default', async ($, on) => {
  standInForEngine(on)
  await $.session.start(START)
  await $.command.run({ ...TYPED, args: 'add Where are we on this?' })
  const run = async (args: string) =>
    (await $.command.run({ ...TYPED, args })).text ?? ''

  await run('name 7 where')
  let ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect(await ui.find({ type: 'Button', text: /where/ })).toBeDefined()
  await ui.unmount()

  await run('name 7')
  ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect(await ui.find({ type: 'Button', text: /status\?/ })).toBeDefined()
  await ui.unmount()
  expect(await run('name 99 x')).toContain('No message has the number "99"')
})

test('the boxed style shows full messages and is remembered', async ($, on) => {
  const seen = standInForEngine(on)
  await $.session.start(START)
  await $.command.run({ ...TYPED, args: 'add Where are we on this?' })
  await $.command.run({ ...TYPED, args: 'style boxed' })
  await $.session.start(START)
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })

  expect(await ui.find({ type: 'Button', text: /Where are we on this\?/ })).toBeDefined()
  await ui.press({ key: 'message-7' })
  expect(seen.sent[0]).toMatchObject({ text: 'Where are we on this?' })
  await ui.unmount()
})

test('the style goes back to compact, and an unknown style changes nothing', async ($, on) => {
  standInForEngine(on)
  await $.session.start(START)
  await $.command.run({ ...TYPED, args: 'style boxed' })
  await $.command.run({ ...TYPED, args: 'style compact' })
  const reply = await $.command.run({ ...TYPED, args: 'style neon' })
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })

  expect(reply.text).toContain('compact or boxed')
  expect(await ui.find({ type: 'Button', text: /agreed/ })).toBeDefined()
  await ui.unmount()
})

test('the row is hidden while Claude works', async ($, on) => {
  standInForEngine(on)
  await $.session.start(START)
  const props = { ...BAND.props, isWorking: true }
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal', props })

  expect(await ui.findAll({ type: 'Button' })).toHaveLength(0)
  await ui.unmount()
})

test('messages are ordered by use: reply, check status, ship', async ($, on) => {
  standInForEngine(on)
  await $.session.start(START)
  const reply = await $.command.run({ ...TYPED, args: 'list' })
  const order = ['Yes, please', 'Looks good', 'your suggestion', 'Anything else', '/show-status', 'commit and push']
  const places = order.map(text => reply.text?.indexOf(text) ?? -1)

  expect(places).toEqual([...places].sort((a, b) => a - b))
  expect(places.includes(-1)).toBe(false)
})

test('a wide Chinese label is cut by cells and still sends the full text', async ($, on) => {
  const seen = standInForEngine(on)
  const text = '請用繁體中文整理重點並附上數字與時間軸說明影響範圍'
  await $.session.start(START)
  await $.command.run({ ...TYPED, args: `add ${text}` })
  await $.command.run({ ...TYPED, args: 'style boxed' })
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })

  // 15 characters of 2 cells and the ellipsis fill the 31 cells of a column.
  expect(await ui.find({ type: 'Button', text: `${text.slice(0, 15)}…` })).toBeDefined()
  await ui.press({ key: 'message-7' })
  expect(seen.sent[0]).toMatchObject({ text })
  await ui.unmount()
})

test('edit keeps the name and the wait for Enter', async ($, on) => {
  const seen = standInForEngine(on)
  await $.session.start(START)
  await $.command.run({ ...TYPED, args: 'name 6 deploy' })
  await $.command.run({ ...TYPED, args: 'edit 6 Please commit, push and open a PR.' })
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })

  expect(await ui.find({ type: 'Button', text: /deploy ↵/ })).toBeDefined()
  await ui.press({ key: 'message-6' })
  expect(seen.sent).toHaveLength(0)
  expect(seen.filled).toEqual([
    { text: 'Please commit, push and open a PR.', mode: 'insert' },
  ])
  await ui.unmount()
})

test('move changes the key; bad edits and moves change nothing', async ($, on) => {
  standInForEngine(on)
  await $.session.start(START)
  const run = async (args: string) =>
    (await $.command.run({ ...TYPED, args })).text ?? ''

  expect(await run('move 6 1')).toContain('1: Please commit and push.')
  expect(await run('move 1 6')).toContain('6: Please commit and push.')
  const before = await run('list')
  expect(await run('move 1 9')).toContain('No message has the number "9"')
  expect(await run('move 0 1')).toContain('No message has the number "0"')
  expect(await run('edit 9 x')).toContain('No message has the number "9"')
  expect(await run('edit 1')).toContain('No new text for 1')
  expect(await run('list')).toBe(before)
})

const TYPED_PROMPT = { origin: { kind: 'composer' }, wait: false } as const

test('the third time you type a message the row offers to save it, once', async ($, on) => {
  standInForEngine(on)
  await $.session.start(START)
  const offered = async () => {
    const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
    const button = await ui.find({ key: 'save-offer' })
    await ui.unmount()

    return button !== undefined
  }

  await $.prompt.submit({ ...TYPED_PROMPT, text: 'continue' })
  await $.prompt.submit({ ...TYPED_PROMPT, text: 'Continue' })
  expect(await offered()).toBe(false)
  await $.prompt.submit({ ...TYPED_PROMPT, text: 'continue ' })
  expect(await offered()).toBe(true)
  await $.prompt.submit({ ...TYPED_PROMPT, text: 'continue' })
  expect(await offered()).toBe(false)
})

test('the offer saves the message; a saved message is never offered', async ($, on) => {
  standInForEngine(on)
  on('ui.toast', () => ({ value: undefined }))
  await $.session.start(START)

  for (let time = 0; time < 3; time += 1) {
    await $.prompt.submit({ ...TYPED_PROMPT, text: 'Anything else?' })
  }
  let ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect(await ui.find({ key: 'save-offer' })).toBeUndefined()
  await ui.unmount()

  for (let time = 0; time < 3; time += 1) {
    await $.prompt.submit({ ...TYPED_PROMPT, text: 'keep going' })
  }
  ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  await ui.press({ key: 'save-offer' })
  await ui.unmount()
  ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect(await ui.find({ key: 'message-7' })).toBeDefined()
  expect(await ui.find({ key: 'save-offer' })).toBeUndefined()
  await ui.unmount()
  expect((await $.command.run({ ...TYPED, args: 'list' })).text).toContain('7: keep going')
})

test('a change made in another session shows when the turn ends', async ($, on) => {
  let saved: unknown
  on('store.get', { key: 'messages' }, () => ({ value: saved }))
  standInForEngine(on)
  on('turn.complete', (_, e) => ({ text: e.answer }))
  await $.session.start(START)
  saved = [{ text: 'from elsewhere', needsEnter: false }]
  await $.turn.complete({
    answer: 'done',
    durationMs: 1,
    isAborted: false,
    turnId: 'turn-1',
    reason: 'answer',
  })
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })

  expect(await ui.findAll({ type: 'Button' })).toHaveLength(1)
  expect(await ui.find({ type: 'Button', text: /from elsewhere/ })).toBeDefined()
  await ui.unmount()
})

test('the boxed style runs down the left column, then the right', async ($, on) => {
  standInForEngine(on)
  await $.session.start(START)
  await $.command.run({ ...TYPED, args: 'style boxed' })
  await $.command.run({ ...TYPED, args: 'add seven' })
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  const left = await ui.find({ key: 'column-1' })
  const right = await ui.find({ key: 'column-2' })

  expect(left?.text).toMatch(/Yes, please.*Looks good.*your suggestion.*Anything else/s)
  expect(right?.text).toMatch(/show-status.*commit and push.*seven/s)
  await ui.unmount()
})

test('only short prompts are kept in memory for the count', () => {
  const timesSent = new Map<string, number>()

  expect(countRepeat(timesSent, 'x'.repeat(1_000_000))).toBe(0)
  expect(countRepeat(timesSent, 'two\nlines')).toBe(0)
  expect(timesSent.size).toBe(0)
  expect(countRepeat(timesSent, 'x'.repeat(60))).toBe(1)
  expect(countRepeat(timesSent, 'Continue')).toBe(1)
  expect(countRepeat(timesSent, 'continue')).toBe(2)
  expect(timesSent.size).toBe(2)
})

test('a long prompt is never offered and clears an open offer', async ($, on) => {
  standInForEngine(on)
  await $.session.start(START)
  const type = async (text: string) => {
    await $.prompt.submit({ ...TYPED_PROMPT, text })
    const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
    const offer = await ui.find({ key: 'save-offer' })
    await ui.unmount()

    return offer !== undefined
  }

  await type('continue')
  await type('continue')
  expect(await type('continue')).toBe(true)

  for (let time = 0; time < 3; time += 1) {
    expect(await type('long '.repeat(20))).toBe(false)
  }
})
