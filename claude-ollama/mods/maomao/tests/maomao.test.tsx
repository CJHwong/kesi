import { expect, mock, test } from 'claude-code/testing'
import type { On } from 'claude-code'

import { POSES } from '../hooks/art'
import { COAT_NAMES, coatAfter, COATS } from '../hooks/coats'
import { CLAIMS, Deck, grumble, LINES, nameOf, OPENERS, topicOf, VERDICTS } from '../hooks/grumbles'
import { isFreeToPlay, lookOf, reactionTo } from '../hooks/mood'
import { addSpeech, slide } from '../hooks/stage'
import { SHOW, TRICK_NAMES, TRICKS, WIDTH } from '../hooks/tricks'

const CALM = {
  reaction: null,
  isWorking: false,
  idleMs: 0,
  contextPercent: 10,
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

function standInForEngine(on: On) {
  mock.store(on)
  const clock = mock.clock(on)
  on('command.register', () => ({ value: { command: 'maomao' } }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('session.measure', (_, e) => e)
  on('session.usage', () => ({
    value: { startedAt: 0, context: { window: 100, percent: 10 }, rateLimits: [] },
  }))

  return clock
}

test('his mood follows the session, the most urgent first', () => {
  expect(lookOf(CALM).says).toBe('')
  expect(lookOf({ ...CALM, idleMs: 300_000 }).says).toBe('zzz')
  expect(lookOf({ ...CALM, hour: 1 }).says).toBe('go to bed')
  expect(lookOf({ ...CALM, hour: 0 }).says).toBe('')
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
  standInForEngine(on)
  const start = { cwd: '/', surface: 'terminal', isInteractive: true } as const
  const isThere = async (maxColumns = 40) => {
    const ui = await $.ui.mount({ ...CELL, props: { ...CELL.props, maxColumns } })
    const cat = await ui.find({ type: 'Text', text: /=\|=|[\u{1FB00}-\u{1FB3B}]/u })
    await ui.unmount()

    return cat !== undefined
  }
  await $.session.start(start)
  await $.command.run({ ...TYPED, args: 'right' })
  expect(await isThere()).toBe(true)
  expect(await isThere(20)).toBe(true)
  expect(await isThere(8)).toBe(false)
  await $.command.run({ ...TYPED, args: 'hide' })
  await $.session.start(start)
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
  standInForEngine(on)
  on('ui.render', { component: 'AbovePromptList' }, ($, e) => {
    const { Text } = $.ui.resolve(e)

    return <Text>the rows</Text>
  })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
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
  on('turn.complete', () => ({ text: '' }))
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
  for (const [name, steps] of Object.entries(TRICKS)) {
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
  standInForEngine(on)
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
  await wear('right')
  expect(await colors()).toContain(COATS.tabby.fur)
  expect(await wear('coat')).toMatch(/ginger/)
  expect(await wear('coat black')).toMatch(/black/)
  expect(await wear('coat plaid')).toMatch(/No such coat/)
  await $.session.start(start)
  expect(await colors()).toContain(COATS.black.fur)
  expect(await colors()).not.toContain(COATS.tabby.fur)
})

test('every coat can be reached in turn, and the last leads to the first', () => {
  const worn = COAT_NAMES.map(coatAfter)

  expect(new Set(worn).size).toBe(COAT_NAMES.length)
  expect(worn.at(-1)).toBe('tabby')
})
