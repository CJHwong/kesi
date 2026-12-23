import { expect, mock, test } from 'claude-code/testing'
import type { On } from 'claude-code'

import { POSES } from '../hooks/art'
import { COAT_NAMES, coatAfter, COATS } from '../hooks/coats'
import { CLAIMS, Deck, grumble, LINES, nameOf, OPENERS, topicOf, VERDICTS } from '../hooks/grumbles'
import { isFreeToPlay, lookOf, reactionTo } from '../hooks/mood'
import { EVENT_SHOW, greeting, PETTINGS } from '../hooks/scenes'
import { dayOf, isQuestion, newsOf } from '../hooks/senses'
import { addSpeech, isOut, slide } from '../hooks/stage'
import { WIDTH } from '../hooks/steps'
import { CATCHES, HOLE_PREVIEW, SHOW, TRICK_NAMES, TRICKS } from '../hooks/tricks'
import { endingOf, endingsIn, taskStartedBy } from '../hooks/watch'
import { feelingOf, WORDS } from '../hooks/words'

const CALM = {
  reaction: null,
  isWorking: false,
  topic: 'start',
  isAsking: false,
  isTyping: false,
  idleMs: 0,
  contextPercent: 10,
  limitPercent: 0,
  tasks: 0,
  kittens: 0,
  day: null,
  hour: 14,
  tick: 0,
} as const
const CELL = {
  plugin: 'maomao',
  component: 'BesidePrompt',
  surface: 'terminal',
  props: { maxColumns: 40, floatRows: 0, floatColumns: 0, isWorking: false, view: {} },
} as const
const TYPED = {
  command: 'maomao',
  origin: { kind: 'composer' },
  presentation: { isFullscreen: true, columns: 120 },
} as const

// No feast, no breakfast, no bedtime.
const AFTERNOON = new Date(2026, 6, 15, 14).getTime()
// She walks in first.
const GREETING_MS = 6000

let percent = 10

function standInForEngine(on: On) {
  percent = 10
  mock.store(on)
  const clock = mock.clock(on, { now: AFTERNOON })
  on('command.register', () => ({ value: { command: 'maomao' } }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('session.measure', (_, e) => e)
  on('session.usage', () => ({
    value: { startedAt: 0, context: { window: 100, percent }, rateLimits: [] },
  }))

  return clock
}

test('his mood follows the session, the most urgent first', () => {
  expect(lookOf(CALM).says).toBe('')
  expect(lookOf({ ...CALM, idleMs: 300_000 }).says).toBe('zzz')
  expect(lookOf({ ...CALM, hour: 1 }).says).toBe('go to bed')
  expect(lookOf({ ...CALM, hour: 0 }).pose).toBe('moon1')
  expect(lookOf({ ...CALM, hour: 2, contextPercent: 82.4 }).says).toBe('context 82%')
  expect(lookOf({ ...CALM, hour: 2, reaction: 'passed' }).says).toBe('tests pass!')
})

test('counts decide the reaction, and other commands get none', () => {
  expect(reactionTo('pytest -q | tail', '20 passed in 1s')).toBe('passed')
  expect(reactionTo('pytest -q | tail', '2 failed, 18 passed')).toBe('failed')
  expect(reactionTo('cd app && npm run test', ' 20 pass\n 0 fail')).toBe('passed')
  expect(reactionTo('claude plugin test .', '\n 0 fail\n 3 pass')).toBe('passed')
  expect(reactionTo('go test ./...', 'ok  \tapp\t0.2s')).toBe('passed')
  expect(reactionTo('cd x && uvx pytest -q', '1 failed in 0.01s')).toBe('failed')
  expect(reactionTo('npx vitest', 'Tests  4 passed (4)')).toBe('passed')
  expect(reactionTo('./scripts/run-unit-tests.sh', '3 passed')).toBe('passed')
  expect(reactionTo('./run-server.sh', '3 passed')).toBe(null)
  expect(reactionTo('cat pytest.ini', '3 passed')).toBe(null)
  expect(reactionTo('git log', '2 failed')).toBe(null)
  expect(reactionTo('pytest', 'usage: pytest')).toBe(null)
})

test('he cheers after a test run, then calms down', async ($, on) => {
  const clock = standInForEngine(on)
  on('tool.call', () => ({ result: {}, text: ' 20 pass\n 0 fail' }) as never)
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.command.run({ ...TYPED, args: 'right' })
  await $.tool.call({ tool: 'Bash', command: 'bun test' })
  const ui = await $.ui.mount(CELL)
  expect(await ui.find({ type: 'Text', text: /tests pass!/ })).toBeDefined()
  await ui.unmount()

  await clock.advance(15_000)
  const later = await $.ui.mount(CELL)
  expect(await later.find({ type: 'Text', text: /tests pass!/ })).toBeUndefined()
  await later.unmount()
})

test('hide removes him and is remembered; a narrow terminal has no room', async ($, on) => {
  const clock = standInForEngine(on)
  const start = { cwd: '/', surface: 'terminal', isInteractive: true } as const
  const isThere = async (maxColumns = 40) => {
    const ui = await $.ui.mount({ ...CELL, props: { ...CELL.props, maxColumns } })
    const cat = await ui.find({ type: 'Text', text: /=\|=|[\u{1FB00}-\u{1FB3B}]/u })
    await ui.unmount()

    return cat !== undefined
  }
  await $.session.start(start)
  await clock.advance(GREETING_MS)
  await $.command.run({ ...TYPED, args: 'right' })
  expect(await isThere()).toBe(true)
  expect(await isThere(20)).toBe(true)
  expect(await isThere(8)).toBe(false)
  await $.command.run({ ...TYPED, args: 'hide' })
  await $.session.start(start)
  await clock.advance(GREETING_MS)
  expect(await isThere()).toBe(false)
  await $.command.run({ ...TYPED, args: 'show' })
  expect(await isThere()).toBe(true)
})

test('he sees a test run that exits with an error', async ($, on) => {
  standInForEngine(on)
  on('tool.call', () =>
    ({ isError: true, result: undefined, text: 'Exit code 1\n1 failed' }) as never,
  )
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.command.run({ ...TYPED, args: 'right' })
  await $.tool.call({ tool: 'Bash', command: 'pytest' })
  const ui = await $.ui.mount(CELL)

  expect(await ui.find({ type: 'Text', text: /ow\. tests/ })).toBeDefined()
  await ui.unmount()
})

test('every pose keeps one size, so the prompt never jumps', () => {
  for (const rows of Object.values(POSES)) {
    const widths = rows.map(runs => [...runs.map(([text]) => text).join('')].length)

    expect(rows).toHaveLength(5)
    // The first row ends at its last block; the others fill the width.
    expect(widths[0]).toBeLessThan(27)
    expect(widths.slice(1)).toEqual([26, 26, 26, 26])
  }
})

test('he sits left of the rows by default, and the rows stay', async ($, on) => {
  const clock = standInForEngine(on)
  on('ui.render', { component: 'AbovePromptList' }, ($, e) => {
    const { Text } = $.ui.resolve(e)

    return <Text>the rows</Text>
  })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await clock.advance(GREETING_MS)
  const row = { plugin: 'quick-messages', tree: { type: 'Text', props: {}, children: ['x'] } }
  const draw = async (bodyColumns: number, hasSurvey = false) => {
    const ui = await $.ui.mount({
      plugin: 'maomao',
      component: 'AbovePromptList',
      surface: 'terminal',
      props: {
        rows: [row],
        hasSurvey,
        isCollapsed: false,
        isWorking: false,
        maxRows: 12,
        bodyColumns,
        scroll: { offset: 0, bodyRows: 11 },
        view: {},
      },
    } as never)
    const big = await ui.find({ type: 'Text', text: /[\u{1FB00}-\u{1FB3B}]/u })
    const small = await ui.find({ type: 'Text', text: /=\|=/ })
    const rows = await ui.find({ type: 'Text', text: /the rows/ })
    await ui.unmount()

    return [big !== undefined, small !== undefined, rows !== undefined]
  }

  expect(await draw(120)).toEqual([true, false, true])
  expect(await draw(95)).toEqual([false, true, true])
  expect(await draw(80)).toEqual([false, false, true])
  expect(await draw(120, true)).toEqual([false, false, true])
  await $.command.run({ ...TYPED, args: 'right' })
  expect(await draw(120)).toEqual([false, false, true])
})

test('she can be petted only while she is in sight', async ($, on) => {
  const clock = standInForEngine(on)
  on('ui.render', { component: 'AbovePromptList' }, ($, e) => {
    const { Text } = $.ui.resolve(e)

    return <Text>the rows</Text>
  })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await clock.advance(GREETING_MS)
  const hasButton = async () => {
    const ui = await $.ui.mount({
      plugin: 'maomao',
      component: 'AbovePromptList',
      surface: 'terminal',
      props: {
        rows: [],
        hasSurvey: false,
        isCollapsed: false,
        isWorking: false,
        maxRows: 12,
        bodyColumns: 120,
        scroll: { offset: 0, bodyRows: 11 },
        view: {},
      },
    } as never)
    const button = await ui.find({ type: 'Button' })
    await ui.unmount()

    return button !== undefined
  }
  expect(await hasButton()).toBe(true)

  await $.command.run({ ...TYPED, args: 'walk' })
  const way = TRICKS.walk.findIndex(({ pose, shift }) => isOut(POSES[pose], shift, WIDTH))
  await clock.advance(TRICKS.walk.slice(0, way).reduce((sum, { ms }) => sum + ms, 10))
  expect(await hasButton()).toBe(false)
  await clock.advance(10_000)
  expect(await hasButton()).toBe(true)
})

const FACTS = { file: 'card.ts', count: 3, minutes: 4, hour: 2 }

test('no line is empty, too long or left with a hole', () => {
  const all = [...Object.values(LINES).flat(), ...OPENERS, ...CLAIMS, ...VERDICTS]
  expect(new Set(all).size).toBe(all.length)

  for (const topic of Object.keys(LINES) as (keyof typeof LINES)[]) {
    for (const file of ['a-name-of-24-characters…', null]) {
      for (const count of [1, 3]) {
        const deck = new Deck(Math.random)
        for (let draw = 0; draw < 60; draw += 1) {
          const line = grumble(deck, topic, { ...FACTS, file, count })
          expect(line).not.toMatch(/[{}]|undefined tool/)
          expect(line.length).toBeGreaterThan(3)
          expect(line.length).toBeLessThan(95)
        }
      }
    }
  }
})

test('a pile is dealt to its end before a line comes back', () => {
  const deck = new Deck(Math.random)
  const drawn = LINES.commit.map(() => grumble(deck, 'commit', FACTS))

  expect(new Set(drawn).size).toBe(LINES.commit.length)
})

test('the topic comes from the tool and its command', () => {
  expect(topicOf('Read', '')).toBe('read')
  expect(topicOf('Bash', 'git -C /x commit -m "test"')).toBe('commit')
  expect(topicOf('Bash', 'cd x && pytest -q')).toBe('test')
  expect(topicOf('Bash', 'rm old.txt')).toBe('remove')
  expect(topicOf('Bash', 'make')).toBe('shell')
  expect(topicOf('mcp__x__y', '')).toBe('start')
  expect(nameOf('/a/b/register.tsx')).toBe('register.tsx')
  expect(nameOf(undefined)).toBe(null)
})

test('the spinner takes his line, but never hides an engine message', async ($, on) => {
  standInForEngine(on)
  on('turn.start', (_, e) => e as never)
  on('turn.complete', (_, e) => ({ text: e.answer }))
  on('ui.render', { component: 'Spinner' }, ($, e) => {
    const { Text } = $.ui.resolve(e)

    return <Text>{e.props.message ?? e.props.word}</Text>
  })
  const draw = async (message: string | null = null) => {
    const ui = await $.ui.mount({
      plugin: 'maomao',
      component: 'Spinner',
      surface: 'terminal',
      props: { word: 'Baking', message, suffix: '…', mode: 'thinking' },
    } as never)
    const text = (await ui.find({ type: 'Text' }))?.text ?? ''
    await ui.unmount()

    return text
  }
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  expect(await draw()).toBe('Baking')
  await $.turn.start({ turnId: 'turn-1' } as never)
  expect(await draw()).not.toBe('Baking')
  expect(await draw('Retrying')).toBe('Retrying')
  await $.command.run({ ...TYPED, args: 'quiet' })
  expect(await draw()).toBe('Baking')
})

const textOf = (runs: readonly (readonly [string, ...unknown[]])[]) =>
  runs.map(([text]) => text).join('')

test('a slide keeps the width and hides him at both edges', () => {
  const row = [['ab', 'fur'], ['  '], ['c', 'eye']] as const

  expect(textOf(slide(row, 0, 8))).toBe('ab  c   ')
  expect(textOf(slide(row, 2, 8))).toBe('  ab  c ')
  expect(textOf(slide(row, -1, 8))).toBe('b  c    ')
  expect(textOf(slide(row, 6, 8))).toBe('      ab')
  expect(textOf(slide(row, 8, 8))).toBe('        ')
  expect(textOf(slide(row, -8, 8))).toBe('        ')
})

test('every step of every trick has room for what he says', () => {
  const ticks = Array.from({ length: 48 }, (_, tick) => tick)
  const lasting = [
    { tasks: 99 },
    { kittens: 1 },
    { kittens: 2 },
    { kittens: 99 },
    { isAsking: true },
    { isTyping: true },
    { limitPercent: 100 },
    { contextPercent: 100 },
    { idleMs: 300_000 },
    { hour: 2 },
    { hour: 7 },
    { hour: 23 },
    { day: 'christmas' as const },
    { isWorking: true },
  ].flatMap(change => ticks.map(tick => ({ ...lookOf({ ...CALM, ...change, tick }), ms: 1500 })))
  const greetings = [8, 14, 23].flatMap(greeting)
  const scenes = { ...TRICKS, ...CATCHES, HOLE_PREVIEW, EVENT_SHOW, greetings, lasting }
  const pettings = PETTINGS.flat()

  for (const [name, steps] of Object.entries({ ...scenes, pettings })) {
    for (const { pose, says, shift, ms } of steps) {
      const [top = []] = POSES[pose]
      const speech = addSpeech(slide(top, shift, WIDTH), says, WIDTH)
      const width = [...textOf(speech.before), ...speech.says, ...textOf(speech.after)].length

      expect([name, pose, speech.says]).toEqual([name, pose, says])
      expect(width).toBe(WIDTH)
      expect(says.length).toBeLessThan(13)
      expect(ms).toBeGreaterThan(99)
    }
  }
})

test('he plays only when nothing else is on his face', () => {
  expect(isFreeToPlay(CALM)).toBe(true)
  expect(isFreeToPlay({ ...CALM, isWorking: true, idleMs: 900_000 })).toBe(true)
  expect(isFreeToPlay({ ...CALM, idleMs: 300_000 })).toBe(false)
  expect(isFreeToPlay({ ...CALM, hour: 3 })).toBe(false)
  expect(isFreeToPlay({ ...CALM, contextPercent: 70 })).toBe(false)
  expect(isFreeToPlay({ ...CALM, reaction: 'failed' })).toBe(false)
})

test('he does a trick on request, and news ends it', async ($, on) => {
  const clock = standInForEngine(on)
  on('tool.call', () => ({ result: {}, text: '1 failed' }) as never)
  const says = async (text: RegExp) => {
    const ui = await $.ui.mount(CELL)
    const found = await ui.find({ type: 'Text', text })
    await ui.unmount()

    return found !== undefined
  }
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.command.run({ ...TYPED, args: 'right' })
  await $.command.run({ ...TYPED, args: 'poop' })
  await clock.advance(800)
  expect(await says(/don't look/)).toBe(true)
  await $.tool.call({ tool: 'Bash', command: 'pytest' })
  expect(await says(/ow\. tests/)).toBe(true)
  await clock.advance(5000)
  expect(await says(/ow\. tests/)).toBe(true)

  for (const trick of TRICK_NAMES) {
    await $.command.run({ ...TYPED, args: trick })
    await clock.advance(30_000)
    expect([trick, await says(/[\u{1FB00}-\u{1FB3B}]/u)]).toEqual([trick, true])
  }
})

test('a trick right after news keeps its own pace', async ($, on) => {
  const clock = standInForEngine(on)
  on('tool.call', () => ({ result: {}, text: '1 failed' }) as never)
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.command.run({ ...TYPED, args: 'right' })
  await $.command.run({ ...TYPED, args: 'mug' })
  await clock.advance(900)
  await $.tool.call({ tool: 'Bash', command: 'pytest' })
  await $.command.run({ ...TYPED, args: 'poop' })
  // The mug step would end after 100 ms, and the first step of this trick after 700.
  await clock.advance(300)
  const ui = await $.ui.mount(CELL)
  expect(await ui.find({ type: 'Text', text: /don't look/ })).toBeUndefined()
  await ui.unmount()
})

test('he starts a trick by himself, but not while hidden', async ($, on) => {
  const clock = standInForEngine(on)
  const looksIn = async (seconds: number) => {
    const seen = new Set<string>()

    for (let second = 0; second < seconds; second += 1) {
      await clock.advance(1000)
      const ui = await $.ui.mount(CELL)
      const parts = await ui.findAll({ type: 'Text' })
      seen.add(parts.map(part => part.text).join('|'))
      await ui.unmount()
    }

    return seen.size
  }
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await clock.advance(GREETING_MS)
  await $.command.run({ ...TYPED, args: 'right' })
  // Sitting still has two looks: open eyes and a blink.
  expect(await looksIn(20)).toBeLessThan(3)
  expect(await looksIn(50)).toBeGreaterThan(2)
  await $.command.run({ ...TYPED, args: 'hide' })
  await clock.advance(20_000)
  expect(await looksIn(70)).toBe(1)
})

test('he stretches when work wakes him from a nap', async ($, on) => {
  const clock = standInForEngine(on)
  on('turn.start', (_, e) => e as never)
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await clock.advance(GREETING_MS)
  await $.command.run({ ...TYPED, args: 'right' })
  await clock.advance(400_000)
  await $.turn.start({ turnId: 'turn-1' } as never)
  await clock.advance(1400)
  const ui = await $.ui.mount(CELL)
  expect(await ui.find({ type: 'Text', text: /mrrrp/ })).toBeDefined()
  await ui.unmount()
})

test('the whole show names every trick, then he sits again', async ($, on) => {
  const clock = standInForEngine(on)
  const seen = new Set<string>()
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.command.run({ ...TYPED, args: 'right' })
  await $.command.run({ ...TYPED, args: 'all' })

  const length = SHOW.reduce((sum, { ms }) => sum + ms, 0)

  for (let at = 0; at < length; at += 500) {
    const ui = await $.ui.mount(CELL)
    const parts = await ui.findAll({ type: 'Text' })
    parts.forEach(part => seen.add(part.text))
    await ui.unmount()
    await clock.advance(500)
  }

  expect(TRICK_NAMES.filter(name => !seen.has(name))).toEqual([])
})

test('a coat is picked by name or in turn, and is remembered', async ($, on) => {
  const clock = standInForEngine(on)
  const start = { cwd: '/', surface: 'terminal', isInteractive: true } as const
  const wear = async (args: string) =>
    ((await $.command.run({ ...TYPED, args })) as { text?: string }).text
  const colors = async () => {
    const ui = await $.ui.mount(CELL)
    const parts = await ui.findAll({ type: 'Text' })
    await ui.unmount()

    return parts.map(part => part.props.color)
  }
  await $.session.start(start)
  await clock.advance(GREETING_MS)
  await wear('right')
  expect(await colors()).toContain(COATS.tabby.fur)
  expect(await wear('coat')).toMatch(/ginger/)
  expect(await wear('coat black')).toMatch(/black/)
  expect(await wear('coat plaid')).toMatch(/No such coat/)
  await $.session.start(start)
  await clock.advance(GREETING_MS)
  expect(await colors()).toContain(COATS.black.fur)
  expect(await colors()).not.toContain(COATS.tabby.fur)
})

test('every coat can be reached in turn, and the last leads to the first', () => {
  const worn = COAT_NAMES.map(coatAfter)

  expect(new Set(worn).size).toBe(COAT_NAMES.length)
  expect(worn.at(-1)).toBe('tabby')
})

const notice = (id: string, status: string) =>
  `<task-notification>\n<task-id>${id}</task-id>\n<status>${status}</status>\n<summary>x</summary>\n</task-notification>`

test('a task is known by the name its tool gives it', () => {
  expect(taskStartedBy('Bash', { stdout: '', backgroundTaskId: 'b1' })).toBe('b1')
  expect(taskStartedBy('Bash', { stdout: 'done' })).toBe(null)
  expect(taskStartedBy('Agent', { status: 'async_launched', agentId: 'a1' })).toBe('a1')
  expect(taskStartedBy('Agent', { status: 'completed', agentId: 'a1' })).toBe(null)
  expect(taskStartedBy('Agent', { status: 'teammate_spawned', agentId: 'a1' })).toBe(null)
  expect(taskStartedBy('Bash', undefined)).toBe(null)
})

test('one message can end several tasks, and a failure is the news', () => {
  const both = endingsIn(`${notice('b1', 'completed')}\n${notice('b2', 'failed')}`)

  expect(both).toEqual([{ id: 'b1', status: 'completed' }, { id: 'b2', status: 'failed' }])
  expect(endingOf(both.map(({ status }) => status))).toBe('escaped')
  expect(endingOf(['completed'])).toBe('caught')
  expect(endingOf(['killed'])).toBe(null)
  expect(endingsIn('<task-notification>mods reloaded</task-notification>')).toEqual([])
})

test('she waits at the hole while a task runs, then shows how it ended', async ($, on) => {
  const clock = standInForEngine(on)
  let started = 'b1'
  on('tool.call', (_, e) =>
    (e.tool === 'TaskStop'
      ? { result: {}, text: '' }
      : { result: { stdout: '', backgroundTaskId: started }, text: '' }) as never,
  )
  on('prompt.submit', (_, e) => ({ text: e.text }))
  const says = async () => {
    const ui = await $.ui.mount(CELL)
    const parts = await ui.findAll({ type: 'Text' })
    await ui.unmount()

    return parts.map(part => part.text).join('|')
  }
  const end = (id: string, status: string) =>
    $.prompt.submit({ text: notice(id, status), origin: { kind: 'task-notification' }, wait: false } as never)
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await clock.advance(GREETING_MS)
  await $.command.run({ ...TYPED, args: 'right' })

  await $.tool.call({ tool: 'Bash', command: 'make', run_in_background: true })
  expect(await says()).toContain('1 running')
  started = 'b2'
  await $.tool.call({ tool: 'Bash', command: 'make', run_in_background: true })
  expect(await says()).toContain('2 running')
  // Longer than any wait for a trick: she does not leave the hole.
  await clock.advance(120_000)
  expect(await says()).toContain('2 running')

  await end('somebody-else', 'failed')
  expect(await says()).toContain('2 running')
  await end('b1', 'completed')
  // She aims before she jumps.
  await clock.advance(3500)
  expect(await says()).toContain('got it')
  await clock.advance(15_000)
  expect(await says()).toContain('1 running')
  await end('b2', 'failed')
  await clock.advance(2000)
  expect(await says()).toContain('it failed')
  await clock.advance(15_000)
  expect(await says()).not.toMatch(/running|failed/)

  started = 'b3'
  await $.tool.call({ tool: 'Bash', command: 'serve', run_in_background: true })
  expect(await says()).toContain('1 running')
  await $.tool.call({ tool: 'TaskStop', task_id: 'b3' })
  expect(await says()).not.toMatch(/running|got it|failed/)
})

test('she knows thanks, blame, news and the calendar', () => {
  expect(feelingOf('thanks!')).toBe('thanked')
  expect(feelingOf('No, that is the old file')).toBe('scolded')
  expect(feelingOf('i like the idea')).toBe('thanked')
  expect(feelingOf('太棒了')).toBe('thanked')
  expect(feelingOf('add a button')).toBe(null)
  expect(feelingOf(`thanks ${'x'.repeat(90)}`)).toBe(null)
  expect(isQuestion('Done.\n\n**Shall I push it?**\n')).toBe(true)
  expect(isQuestion('要合併嗎？')).toBe(true)
  expect(isQuestion('Why? Because.')).toBe(false)
  expect(newsOf('commit', 'git commit -m x', false)).toBe('commit')
  expect(newsOf('commit', 'git commit -m x', true)).toBe('error')
  expect(newsOf('shell', 'gh pr merge 5 --squash', false)).toBe('merge')
  expect(newsOf('shell', 'make', false)).toBe(null)
  expect(dayOf(new Date(2026, 11, 24))).toBe('christmas')
  expect(dayOf(new Date(2027, 0, 1))).toBe('newYear')
  expect(dayOf(new Date(2027, 1, 6))).toBe('lunarNewYear')
  expect(dayOf(new Date(2026, 6, 15))).toBe(null)
})

test('she reads feelings in English and in Taiwan Chinese', () => {
  const said = {
    scolded: ['nice try', 'You broke it', '不行！', '怎麼又壞了', '不對，是另一個檔案'],
    sorry: ['Sorry, my typo', '對不起', '不好意思，我貼錯了'],
    adored: ['so cute!', '好可愛喔', '哇，好可愛'],
    thanked: ['ok thanks', 'it works!', '好，謝謝', '辛苦了', '不錯', '太厲害了吧'],
    laughed: ['haha', 'LOL', '哈哈哈哈', '笑死'],
    greeted: ['hi', 'Good morning!', '早安～', '哈囉 maomao', '你好啊'],
    leaving: ['good night', '晚安', '好，收工！', '掰掰'],
  }

  for (const [feeling, messages] of Object.entries(said)) {
    expect(messages.map(message => [message, feelingOf(message)])).toEqual(messages.map(message => [message, feeling]))
  }
})

test('plain work stirs no feeling', () => {
  const plain = [
    'type the text', 'highlight the row', 'hello world page is blank', 'goodbye email template', 'no-op the hook',
    'notify the team', 'cool down timer', 'badge color', '你好像沒有存檔', '早上的 log 在哪', '不要刪掉 log', '好的',
    '不行的話用另一個', '下班前部署', '強制推送', '水平置中', '錯誤訊息改中文', '再見到這個錯誤就停', 'yes', 'nicely format it',
  ]

  expect(plain.filter(message => feelingOf(message) !== null)).toEqual([])
})

test('the dictionary stays small and says nothing twice', () => {
  const words = Object.values(WORDS).flatMap(({ opens = [], alone = [] }) => [...opens, ...alone])

  expect(new Set(words).size).toBe(words.length)
  expect(words.length).toBeLessThan(300)
})

test('what needs you comes before what runs, and that before the work', () => {
  const busy = { ...CALM, isWorking: true, topic: 'read', tasks: 1, kittens: 2 } as const
  const poses = (moment: Parameters<typeof lookOf>[0]) =>
    new Set(Array.from({ length: 64 }, (_, tick) => lookOf({ ...moment, tick }).pose))

  expect(lookOf({ ...busy, isAsking: true }).says).toBe('your turn')
  expect(lookOf({ ...CALM, isAsking: true, isTyping: true }).pose).toBe('perk1')
  expect([...poses(busy)]).toEqual(expect.arrayContaining(['hole1', 'kittenB1', 'read1']))
  expect(poses({ ...busy, isTyping: true }).has('perk1')).toBe(false)
  expect(lookOf({ ...CALM, isTyping: true }).pose).toBe('perk1')
  expect(lookOf({ ...CALM, limitPercent: 93 }).says).toBe('limit 93%')
  expect(poses({ ...CALM, day: 'christmas' })).toEqual(new Set(['santa1', 'santa2']))
})

test('she holds still while nobody looks, but still tells the news', async ($, on) => {
  const clock = standInForEngine(on)
  on('tool.call', () => ({ isError: true, result: undefined, text: 'no' }) as never)
  on('turn.complete', (_, e) => ({ text: e.answer }))
  on('state.get', { plugin: 'engine', key: 'focus' }, () => ({ value: { value: 'blurred', version: 1 } }))
  const drawing = async () => {
    const ui = await $.ui.mount(CELL)
    const parts = await ui.findAll({ type: 'Text' })
    await ui.unmount()

    return parts.map(part => part.text).join('|')
  }
  const drawingsIn = async (seconds: number) => {
    const seen = new Set<string>()

    for (let second = 0; second < seconds; second += 1) {
      await clock.advance(1000)
      seen.add(await drawing())
    }

    return seen.size
  }
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.command.run({ ...TYPED, args: 'right' })
  await clock.advance(GREETING_MS)
  await clock.advance(20_000)
  expect(await drawingsIn(100)).toBe(1)
  await $.tool.call({ tool: 'Bash', command: 'make' })
  expect(await drawing()).toContain('was that me?')
  await $.turn.complete({ turnId: 'turn-1', reason: 'answer', answer: 'Shall I?' } as never)
  await clock.advance(20_000)
  expect(await drawing()).toContain('your turn')

  // Who pets her is there.
  await $.command.run({ ...TYPED, args: '' })
  expect(await drawingsIn(100)).toBeGreaterThan(1)
})

test('each event has its scene', async ($, on) => {
  const clock = standInForEngine(on)
  let answer: unknown = { result: {}, text: '' }
  let whileBusy = ''
  const says = async () => {
    const ui = await $.ui.mount(CELL)
    const parts = await ui.findAll({ type: 'Text' })
    await ui.unmount()

    return parts.map(part => part.text).join('|')
  }
  on('tool.call', async (_, e) => {
    if (e.tool === 'Agent') {
      await clock.advance(1500)
      whileBusy = await says()
    }

    return answer as never
  })
  on('turn.start', (_, e) => e as never)
  on('turn.complete', (_, e) => ({ text: e.answer }))
  on('prompt.submit', (_, e) => ({ text: e.text }))
  on('session.receive', (_, e) => e as never)
  const settle = () => clock.advance(20_000)
  const type = (text: string) =>
    $.prompt.submit({ text, origin: { kind: 'composer' }, wait: false } as never)

  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.command.run({ ...TYPED, args: 'right' })
  await settle()

  await type('thank you')
  expect(await says()).toContain('purrrr')
  await type('wrong file')
  expect(await says()).toContain('hmpf')
  await settle()

  await $.turn.start({ turnId: 'turn-1' } as never)
  await $.tool.call({ tool: 'Bash', command: 'git push' })
  expect(await says()).toContain('liftoff')
  await $.tool.call({ tool: 'Bash', command: 'gh pr merge 5' })
  expect(await says()).toContain('merged!')
  await settle()
  answer = { isError: true, result: undefined, text: 'no' }
  await $.tool.call({ tool: 'Bash', command: 'make' })
  expect(await says()).toContain('eek!')
  await settle()
  await $.tool.call({ tool: 'Bash', command: 'make' })
  expect(await says()).not.toContain('eek!')

  answer = { result: {}, text: '' }
  await $.tool.call({ tool: 'Agent', prompt: 'x', description: 'x' } as never)
  expect(whileBusy).toContain('1 out')
  await settle()
  expect(await says()).not.toMatch(/ out/)

  await $.turn.complete({ turnId: 'turn-1', reason: 'aborted', answer: '' } as never)
  expect(await says()).toContain('ok, ok')
  await settle()
  await $.turn.start({ turnId: 'turn-2' } as never)
  await $.turn.complete({ turnId: 'turn-2', reason: 'answer', answer: 'Red or blue?' } as never)
  await settle()
  expect(await says()).toContain('your turn')
  await $.turn.start({ turnId: 'turn-3' } as never)
  await settle()
  expect(await says()).not.toContain('your turn')
  percent = 1
  // A trick she started by herself may end first.
  for (let wait = 0; wait < 60 && !(await says()).includes('squeeze'); wait += 1) {
    await clock.advance(500)
  }

  expect(await says()).toContain('squeeze')
})

test('a click pets her, and too many clicks do not', async ($, on) => {
  const clock = standInForEngine(on)
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await clock.advance(GREETING_MS)
  const ui = await $.ui.mount({
    plugin: 'maomao',
    component: 'AbovePromptList',
    surface: 'terminal',
    props: {
      rows: [],
      hasSurvey: false,
      isCollapsed: false,
      isWorking: false,
      maxRows: 12,
      bodyColumns: 120,
      scroll: { offset: 0, bodyRows: 11 },
      view: {},
    },
  } as never)
  const click = async () => {
    await ui.press({ key: 'pet' })
    const parts = await ui.findAll({ type: 'Text' })

    return parts.map(part => part.text).join('|')
  }

  expect(await click()).toContain('purr')
  await click()
  await click()
  await click()
  expect(await click()).toContain('enough!')
  await ui.unmount()
})
