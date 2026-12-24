import { expect, mock, test } from 'claude-code/testing'
import type { On } from 'claude-code'

import { activityOf, parseCard, promptFor, rowsSince } from '../hooks/card'

const CARD = {
  goal: 'Ship the mod',
  done: ['Wrote tests'],
  open: ['Install it'],
  needsYou: ['Approve the release?'],
}
const PANE = {
  plugin: 'status-card',
  component: 'Pane',
  requestId: 'status-card',
  surface: 'terminal',
  props: {
    title: 'Status',
    isFocused: false,
    bodyColumns: 40,
    placement: 'dock',
    scroll: { offset: 0, bodyRows: 20 },
    view: {},
  },
} as const
const TYPED = {
  command: 'card',
  args: '',
  origin: { kind: 'composer' },
  presentation: { isFullscreen: true, columns: 120 },
} as const
const TURN = {
  answer: 'done',
  durationMs: 1,
  isAborted: false,
  turnId: 'turn-1',
  reason: 'answer',
} as const
const USAGE = {
  input_tokens: 1,
  output_tokens: 1,
  cache_creation_input_tokens: 0,
  cache_read_input_tokens: 0,
}

const KEPT = 'left behind in /u/me/app'

function standInForEngine(on: On, entries: Record<string, unknown> = {}) {
  const seen = { prompts: [] as unknown[], replies: [JSON.stringify(CARD)] }
  const rows = [{ role: 'user', text: 'ship it', uuid: 'row-1', toolUses: [] }]
  const clock = mock.clock(on)
  mock.store(on, entries)
  on('command.register', () => ({ value: { command: 'card' } }))
  on('session.cwd', () => ({ value: '/u/me/app' }) as never)
  on('session.root', () => ({ value: '/u/me/app' }) as never)
  on('env.get', () => ({ value: '/u/me' }) as never)
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('ui.close', () => ({ value: undefined }))
  on('turn.complete', (_, e) => ({ text: e.answer }))
  on('session.messages', () => ({ value: [...rows] as never }))
  on('model.complete', (_, e) => {
    seen.prompts.push(e.prompt)

    return { value: { isAnswered: true, text: seen.replies.at(-1) ?? '', usage: USAGE } as never }
  })

  return { seen, rows, clock }
}

test('only new rows are read; after a compaction the newest stand in', () => {
  const rows = ['a', 'b', 'c'].map(uuid => ({ role: 'user', text: uuid, uuid }))

  expect(rowsSince(rows, null)).toHaveLength(3)
  expect(rowsSince(rows, 'b').map(row => row.text)).toEqual(['c'])
  expect(rowsSince(rows, 'c')).toHaveLength(0)
  expect(rowsSince(rows, 'gone')).toHaveLength(3)
})

test('a long message keeps its start and its closing question', () => {
  const prompt = promptFor(null, [
    { role: 'assistant', text: `START${'x'.repeat(9000)}Shall I ship?` },
  ])

  expect(prompt).toContain('START')
  expect(prompt).toContain('Shall I ship?')
  expect(prompt.length).toBeLessThan(2200)
})

test('a reply that is not a card is refused', () => {
  expect(parseCard(`Here: ${JSON.stringify(CARD)}`)).toEqual(CARD)
  expect(parseCard('no card')).toBe(null)
  expect(parseCard('{broken}')).toBe(null)
  expect(parseCard('{"goal":"x","done":"y","open":[],"needsYou":[]}')).toBe(null)
})

test('only opening the card and refresh run Haiku', async ($, on) => {
  const { seen, rows, clock } = standInForEngine(on)
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.turn.complete(TURN)
  await clock.settle()
  expect(seen.prompts).toHaveLength(0)

  await $.command.run(TYPED)
  await clock.settle()
  expect(seen.prompts).toHaveLength(1)

  rows.push({ role: 'user', text: 'and tag it', uuid: 'row-2', toolUses: [] })
  await $.turn.complete(TURN)
  await clock.advance(600_000)
  expect(seen.prompts).toHaveLength(1)

  const ui = await $.ui.mount(PANE)
  expect(await ui.find({ type: 'Text', text: /Approve the release/ })).toBeDefined()
  await ui.press({ key: 'refresh' })
  await clock.settle()
  await ui.unmount()
  expect(seen.prompts).toHaveLength(2)
  expect(String(seen.prompts[1])).toContain('and tag it')
  expect(String(seen.prompts[1])).not.toContain('ship it')
  await $.command.run(TYPED)
})

test('a failed update says so and keeps the old card', async ($, on) => {
  const { seen, rows, clock } = standInForEngine(on)
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.command.run(TYPED)
  await clock.settle()
  seen.replies.push('sorry')
  rows.push({ role: 'user', text: 'next', uuid: 'row-2', toolUses: [] })
  const ui = await $.ui.mount(PANE)
  await ui.press({ key: 'refresh' })
  await clock.settle()

  expect(await ui.find({ type: 'Text', text: /Last update failed/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /Ship the mod/ })).toBeDefined()
  await ui.unmount()
  await $.command.run(TYPED)
})

test('the live line names the running tool call and leaves with the turn', async ($, on) => {
  const { clock } = standInForEngine(on)
  on('tool.call', () => ({ result: {}, text: '' }) as never)
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.command.run(TYPED)
  await clock.settle()
  const now = async () => {
    const ui = await $.ui.mount(PANE)
    const line = await ui.find({ type: 'Text', text: /^Now: / })
    await ui.unmount()

    return line?.text
  }

  await $.tool.call({ tool: 'Bash', command: 'ls', description: 'List files' })
  expect(await now()).toContain('List files')
  await $.turn.complete(TURN)
  expect(await now()).toBeUndefined()
  expect(activityOf({ tool: 'Read', file_path: '/a/b/card.ts' })).toBe('Read card.ts')
  await $.command.run(TYPED)
})

test('sent, deleted and left behind come from the commands, without Haiku', async ($, on) => {
  const { seen, clock } = standInForEngine(on)
  const there = new Set(['/u/me/Movies'])
  on('tool.call', (_, e) => {
    const command = String((e as { command?: string }).command)
    if (command.startsWith('mkdir')) ['/tmp/work', '/u/me/spare'].forEach(path => there.add(path))
    const text = command.includes('refused') ? 'PreToolUse:Bash hook error: no' : 'Exit code 1'

    return { result: {}, text, isError: /merge|refused/.test(command) } as never
  })
  on('fs.exists', (_, e) => ({ value: there.has((e as { path: string }).path) }) as never)
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  const run = (command: string) => $.tool.call({ tool: 'Bash', command })
  await run('mkdir -p /tmp/work ~/spare ~/Movies && git push')
  await run('rm ~/refused')
  await run('rm ~/old/a ~/old/b')
  await run('gh pr merge 5')
  await $.command.run(TYPED)
  await clock.settle()
  const haikuCalls = seen.prompts.length
  const pane = async () => {
    const ui = await $.ui.mount(PANE)
    const texts = (await ui.findAll({ type: 'Text' })).map(part => part.text).join('|')

    return { ui, texts }
  }

  const first = await pane()
  expect(first.texts).toContain('Pushed')
  expect(first.texts).toContain('Merged')
  expect(first.texts).toContain('not sure it worked')
  expect(first.texts).toContain('2 items from ~/old')
  expect(first.texts).toContain('a, b')
  expect(first.texts).not.toContain('refused')
  expect(first.texts).toContain('folder ~/spare')
  // It was there before the command ran, so the session did not make it.
  expect(first.texts).not.toContain('Movies')
  await first.ui.unmount()

  there.delete('/tmp/work')
  for (const branch of ['a', 'b', 'c', 'd', 'e']) await run(`git push origin ${branch}`)
  await $.turn.complete(TURN)
  const second = await pane()
  expect(second.texts).not.toContain('/tmp/work')
  expect(second.texts).toContain('folder ~/spare')
  expect(second.texts).not.toContain('Merged')
  await second.ui.press({ key: 'all-deeds' })
  await second.ui.unmount()
  const third = await pane()
  expect(third.texts).toContain('Merged')
  await third.ui.unmount()
  expect(seen.prompts).toHaveLength(haikuCalls)
  await $.command.run(TYPED)
})

test('what other sessions left behind is shown until it is gone or forgotten', async ($, on) => {
  const spare = { kind: 'folder', name: '/u/me/spare' }
  const old = { kind: 'folder', name: '/u/me/old' }
  const { clock } = standInForEngine(on, {
    [KEPT]: [spare, old],
    'left behind in /u/me/other': [{ kind: 'folder', name: '/u/me/elsewhere' }],
  })
  const gone = new Set(['/u/me/old', '/u/me/fresh'])
  on('tool.call', () => {
    gone.delete('/u/me/fresh')

    return { result: {}, text: '' } as never
  })
  on('fs.exists', (_, e) => ({ value: !gone.has((e as { path: string }).path) }) as never)
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.tool.call({ tool: 'Bash', command: 'mkdir ~/fresh' })
  await $.command.run(TYPED)
  await clock.settle()

  const ui = await $.ui.mount(PANE)
  const texts = async () => (await ui.findAll({ type: 'Text' })).map(part => part.text).join('|')
  const [own = '', earlier = ''] = (await texts()).split('Left behind earlier')
  expect(own).toContain('folder ~/fresh')
  expect(earlier).toContain('folder ~/spare')
  expect(earlier).not.toMatch(/~.(?:fresh|old|elsewhere)/)

  await ui.press({ key: 'forget' })
  await clock.settle()
  expect(await texts()).not.toContain('Left behind earlier')
  await ui.unmount()
  await $.command.run(TYPED)
  // Opening it again reads the saved list: what was forgotten stays away.
  await $.command.run(TYPED)
  await clock.settle()
  const again = await $.ui.mount(PANE)
  const after = (await again.findAll({ type: 'Text' })).map(part => part.text).join('|')
  expect(after).toContain('folder ~/fresh')
  expect(after).not.toContain('spare')
  await again.unmount()
  await $.command.run(TYPED)
})
