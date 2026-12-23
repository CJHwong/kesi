import { atom, read, update } from 'claude-code'
import type {
  BoxProps,
  ElementConstructor,
  EngineInterface,
  Register,
  RenderElement,
  TextProps,
} from 'claude-code'

import type { Coat, Look, Side } from '../types'
import { POSES } from './art'
import type { Run } from './art'
import { COAT_NAMES, coatAfter, COATS, isCoat } from './coats'
import { Deck, grumble, nameOf, topicOf } from './grumbles'
import type { Topic } from './grumbles'
import { isFreeToPlay, lookOf, NAP_AFTER_MS, reactionTo } from './mood'
import type { Moment, Reaction } from './mood'
import { addSpeech, slide } from './stage'
import { isTrick, SHOW, TRICK_NAMES, TRICKS, WIDTH } from './tricks'
import type { Step, Trick } from './tricks'

const HIDDEN_KEY = 'isHidden'
const SIDE_KEY = 'side'
const COAT_KEY = 'coat'
const QUIET_KEY = 'isQuiet'
const TICK_MS = 1500
const REACTION_MS = 12_000
const SMALL_WIDTH = 12
// The widest row that other mods draw next to him, and the space between.
const ROWS_WIDTH = 76
const GAP = 2
const CALM: Look = { pose: 'calm', face: '(o.o)', says: '', shift: 0 }
const lookAtom = atom({ plugin: 'maomao', key: 'look' } as const, CALM, {
  shape: 'look-3',
})
const hiddenAtom = atom({ plugin: 'maomao', key: 'isHidden' } as const, false)
const sideAtom = atom({ plugin: 'maomao', key: 'side' } as const, 'left')
const coatAtom = atom({ plugin: 'maomao', key: 'coat' } as const, 'tabby')
const lineAtom = atom({ plugin: 'maomao', key: 'line' } as const, null)
const quietAtom = atom({ plugin: 'maomao', key: 'isQuiet' } as const, false)
// Long enough to read a line, short enough to follow the work.
const LINE_MIN_MS = 6000
const LINE_MAX_MS = 20_000
const LONG_TURN_MS = 120_000
// Often enough to be found out, rare enough to forget he does it.
const TRICK_MIN_MS = 25_000
const TRICK_SPREAD_MS = 35_000
const NIGHT_UNTIL = 6
const NIGHT_CHANCE = 0.25
type Size = 'big' | 'small'
type Elements = {
  Box: ElementConstructor<BoxProps>
  Text: ElementConstructor<TextProps>
}

let isWorking = false
let lastActiveAt = 0
let tick = 0
let turnStartedAt = 0
let lineSaidAt = -Infinity
const deck = new Deck(Math.random)
const topicCounts = new Map<Topic, number>()
let nextTrickAt = Infinity
let stepsLeft: Step[] = []
let stepTimer: { cancel: () => void } | null = null
let reaction: { kind: Reaction; until: number } | null = null

function sizeFor(columns: number): Size | null {
  if (columns >= WIDTH) {
    return 'big'
  }

  return columns >= SMALL_WIDTH ? 'small' : null
}

function catOf({ Box, Text }: Elements, look: Look, size: Size, coat: Coat): RenderElement {
  const { pose, face, says, shift } = look

  if (size === 'small') {
    return (
      <Box flexDirection="column" width={SMALL_WIDTH} flexShrink={0} alignItems="center">
        <Text dimColor wrap="truncate-end">
          {says === '' ? ' ' : says}
        </Text>
        <Text>{'/\\_/\\'}</Text>
        <Text>{face}</Text>
        <Text dimColor>{'=|==|==|='}</Text>
      </Box>
    )
  }

  const [top = [], ...rows] = POSES[pose].map(row => slide(row, shift, WIDTH))
  const speech = addSpeech(top, says, WIDTH)
  const draw = (runs: Run[]) =>
    runs.map(([text, shade, background]) => (
      <Text
        color={shade && COATS[coat][shade]}
        backgroundColor={background && COATS[coat][background]}
      >
        {text}
      </Text>
    ))

  return (
    <Box flexDirection="column" width={WIDTH} flexShrink={0}>
      <Text wrap="truncate-end">
        {draw(speech.before)}
        <Text dimColor>{speech.says}</Text>
        {draw(speech.after)}
      </Text>
      {rows.map(row => (
        <Text wrap="truncate-end">{draw(row)}</Text>
      ))}
    </Box>
  )
}

async function say(
  $: EngineInterface,
  topic: Topic,
  file: string | null = null,
): Promise<void> {
  const now = await $.clock.now()
  const hour = new Date(now).getHours()
  const isNews = topic === 'passed' || topic === 'failed'
  const isNight = hour < NIGHT_UNTIL && !isNews && deck.isLucky(NIGHT_CHANCE)
  const isTooSoon = now - lineSaidAt < LINE_MIN_MS && !isNews

  if (isTooSoon || (await read($, quietAtom))) {
    return
  }

  lineSaidAt = now
  const line = grumble(deck, isNight ? 'night' : topic, {
    file,
    count: topicCounts.get(topic) ?? 0,
    minutes: Math.floor((now - turnStartedAt) / 60_000),
    hour: hour % 12 || 12,
  })
  await update($, lineAtom, () => line)
}

async function fillSilence($: EngineInterface): Promise<void> {
  const now = await $.clock.now()

  if (isWorking && now - lineSaidAt >= LINE_MAX_MS) {
    await say($, now - turnStartedAt >= LONG_TURN_MS ? 'long' : 'start')
  }
}

// The old timer must go, or it would also move the new steps on.
function setSteps(steps: Step[]): void {
  stepTimer?.cancel()
  stepTimer = null
  stepsLeft = steps
}

async function react($: EngineInterface, kind: Reaction): Promise<void> {
  // News ends a trick, and the next one waits its turn.
  setSteps([])
  await planTrick($)
  reaction = { kind, until: (await $.clock.now()) + REACTION_MS }
  await refreshLook($)
}

async function show($: EngineInterface, look: Look): Promise<void> {
  const shown = await read($, lookAtom)
  const isSame =
    look.pose === shown.pose && look.says === shown.says && look.shift === shown.shift

  // A write redraws the screen, so write only a real change.
  if (!isSame) {
    await update($, lookAtom, () => look)
  }
}

async function planTrick($: EngineInterface): Promise<void> {
  nextTrickAt = (await $.clock.now()) + TRICK_MIN_MS + Math.random() * TRICK_SPREAD_MS
}

async function play($: EngineInterface, steps: Step[]): Promise<void> {
  reaction = null
  setSteps([...steps])
  await playStep($)
}

async function playStep($: EngineInterface): Promise<void> {
  const [step] = stepsLeft

  if (step === undefined) {
    await planTrick($)
    await refreshLook($)

    return
  }

  const { ms, ...look } = step
  await show($, look)
  stepTimer = $.clock.after(ms, async () => {
    stepsLeft = stepsLeft.slice(1)
    await playStep($)
  })
}

async function momentOf($: EngineInterface): Promise<Moment> {
  const now = await $.clock.now()
  const { context } = await $.session.usage()

  return {
    reaction: reaction !== null && now < reaction.until ? reaction.kind : null,
    isWorking,
    idleMs: now - lastActiveAt,
    contextPercent: context.percent ?? 0,
    hour: new Date(now).getHours(),
    tick,
  }
}

async function refreshLook($: EngineInterface): Promise<void> {
  if (stepsLeft.length > 0) {
    return
  }

  tick += 1
  const moment = await momentOf($)
  const isDue = (await $.clock.now()) >= nextTrickAt

  if (isDue && isFreeToPlay(moment) && !(await read($, hiddenAtom))) {
    await play($, TRICKS[deck.deal('trick', TRICK_NAMES) as Trick])

    return
  }

  await show($, lookOf(moment))
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    await $.command.register({
      name: 'maomao',
      description: 'Pet, move or hide the cat, ask for a trick, or stop the reviews',
      argumentHint: `[coat ${COAT_NAMES.join(' | ')}] [left | right | hide | show | quiet | talk | all | ${TRICK_NAMES.join(' | ')}]`,
      immediate: true,
    })
    lastActiveAt = await $.clock.now()
    const isHidden = (await $.store.get(HIDDEN_KEY)) === true
    await update($, hiddenAtom, () => isHidden)
    const side = await $.store.get(SIDE_KEY)
    await update($, sideAtom, (): Side => (side === 'right' ? 'right' : 'left'))
    const coat = await $.store.get(COAT_KEY)
    await update($, coatAtom, (): Coat => (isCoat(coat) ? coat : 'tabby'))
    const isQuiet = (await $.store.get(QUIET_KEY)) === true
    await update($, quietAtom, () => isQuiet)
    await planTrick($)
    $.clock.every(TICK_MS, () => refreshLook($))
    $.clock.every(TICK_MS, () => fillSilence($))

    return next(e)
  })

  on('command.run', { command: 'maomao' }, async ($, e) => {
    const action = e.args.trim()

    if (action === 'hide' || action === 'show') {
      const isHidden = action === 'hide'
      await $.store.set(HIDDEN_KEY, isHidden)
      await update($, hiddenAtom, () => isHidden)
      const text = isHidden ? 'Maomao left. The keyboard is still warm.' : 'Maomao is back.'

      return { text, isTextDisplayOnly: true }
    }

    if (action === 'quiet' || action === 'talk') {
      const isQuiet = action === 'quiet'
      await $.store.set(QUIET_KEY, isQuiet)
      await update($, quietAtom, () => isQuiet)
      const text = isQuiet ? 'Maomao judges in silence.' : 'Maomao has notes.'

      return { text, isTextDisplayOnly: true }
    }

    if (action === 'left' || action === 'right') {
      await $.store.set(SIDE_KEY, action)
      await update($, sideAtom, () => action)

      return { text: `Maomao sits on the ${action}.`, isTextDisplayOnly: true }
    }

    const [verb, name] = action.split(/\s+/)

    if (verb === 'coat') {
      const coat = name === undefined ? coatAfter(await read($, coatAtom)) : name

      if (!isCoat(coat)) {
        return { text: `No such coat. Pick ${COAT_NAMES.join(', ')}.`, isTextDisplayOnly: true }
      }

      await $.store.set(COAT_KEY, coat)
      await update($, coatAtom, () => coat)

      return { text: `Maomao wears ${coat}.`, isTextDisplayOnly: true }
    }

    if (action === 'all') {
      await play($, SHOW)

      return { text: 'Maomao does the whole show.', isTextDisplayOnly: true }
    }

    if (isTrick(action)) {
      await play($, TRICKS[action])

      return { text: 'Maomao was going to do that anyway.', isTextDisplayOnly: true }
    }

    await react($, 'petted')

    return { text: 'Maomao purrs.', isTextDisplayOnly: true }
  })

  on('turn.start', async ($, e, next) => {
    if (e.agentId === undefined) {
      turnStartedAt = await $.clock.now()
      const wasNapping = !isWorking && turnStartedAt - lastActiveAt >= NAP_AFTER_MS
      isWorking = true
      lineSaidAt = -Infinity
      topicCounts.clear()
      await say($, 'start')

      if (wasNapping) {
        await play($, TRICKS.stretch)
      }
    }

    return next(e)
  })

  on('turn.complete', async ($, e, next) => {
    if (e.agentId === undefined) {
      isWorking = false
      await update($, lineAtom, () => null)
      lastActiveAt = await $.clock.now()
    }

    return next(e)
  })

  on('tool.call', async ($, e, next) => {
    if (e.agentId === undefined) {
      const { command, file_path: path } = { ...e } as Record<string, unknown>
      const topic = topicOf(e.tool, typeof command === 'string' ? command : '')
      topicCounts.set(topic, (topicCounts.get(topic) ?? 0) + 1)
      await say($, topic, nameOf(path))
    }

    return next(e)
    // A joke must never cost a tool call.
  }).catch(($, e, next) => next(e))

  // The engine's own messages, such as a retry, are news: they stay.
  on('ui.render', { component: 'Spinner' }, async ($, e, next) => {
    const line = await read($, lineAtom)
    const isQuiet = await read($, quietAtom)

    return line === null || isQuiet || e.props.message !== null
      ? next(e)
      : next({ ...e, props: { ...e.props, word: line } })
  })

  on('tool.call', { tool: 'Bash' }, async ($, e, next) => {
    const ran = await next(e)
    const kind = reactionTo(e.command, ran.text ?? '')

    if (kind !== null) {
      await react($, kind)
      await say($, kind)
    }

    return ran
    // The cat must never cost a tool result.
  }).catch(($, e, next) => next(e))

  // Left: beside the rows above the prompt. The engine has no slot there, so
  // this wraps the rows; their buttons and keys stay their own.
  on('ui.render', { component: 'AbovePromptList' }, async ($, e, next) => {
    const isHidden = await read($, hiddenAtom)
    const side = await read($, sideAtom)
    const taken = e.props.rows.length > 0 ? ROWS_WIDTH + GAP : 0
    const size = sizeFor(e.props.bodyColumns - taken)

    if (isHidden || side !== 'left' || e.props.hasSurvey || size === null) {
      return next(e)
    }

    const elements = $.ui.resolve(e)
    const { Box } = elements
    const look = await read($, lookAtom)
    const coat = await read($, coatAtom)

    return (
      <Box flexDirection="row" alignItems="flex-end" columnGap={GAP}>
        {catOf(elements, look, size, coat)}
        <Box flexDirection="column" flexShrink={1}>
          {await next(e)}
        </Box>
      </Box>
    )
  })

  on('ui.render', { component: 'BesidePrompt' }, async ($, e, next) => {
    const isHidden = await read($, hiddenAtom)
    const side = await read($, sideAtom)
    const size = sizeFor(e.props.maxColumns)

    if (isHidden || side !== 'right' || size === null) {
      return next(e)
    }

    const look = await read($, lookAtom)
    const coat = await read($, coatAtom)

    return catOf($.ui.resolve(e), look, size, coat)
  })
}
