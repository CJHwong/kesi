import { atom, read, update } from 'claude-code'
import type {
  BoxProps,
  ButtonProps,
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
import { isFreeToPlay, isTestCommand, lookOf, NAP_AFTER_MS, reactionTo } from './mood'
import type { Moment, Reaction } from './mood'
import { EVENT_SHOW, FEELINGS, greeting, MOMENTS, NEWS, PETTINGS } from './scenes'
import { dayOf, isQuestion, newsOf } from './senses'
import { addSpeech, isOut, slide } from './stage'
import { stillOf, WIDTH } from './steps'
import type { Step } from './steps'
import { CATCHES, HOLE_PREVIEW, isTrick, SHOW, TRICK_NAMES, TRICKS } from './tricks'
import type { Trick } from './tricks'
import { endingOf, endingsIn, taskStartedBy } from './watch'
import { feelingOf } from './words'

const HIDDEN_KEY = 'isHidden'
const SIDE_KEY = 'side'
const COAT_KEY = 'coat'
const QUIET_KEY = 'isQuiet'
const TICK_MS = 1500
// Nobody looks: she holds still, and only checks for news now and then.
const AWAY_TICK_MS = 10_000
const REACTION_MS = 12_000
const SMALL_WIDTH = 12
// A button keeps one column at its left.
const BUTTON_EDGE = 1
// A pet after a longer break is the first one again.
const PET_MEMORY_MS = 15_000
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
const TYPING_MS = 4000
// One fright a minute: a row of failed commands is not a row of frights.
const STARTLE_EVERY_MS = 60_000
// Only a compaction or a cleared conversation empties the context so fast.
const EMPTIED_PERCENT = 5
const NIGHT_UNTIL = 6
const NIGHT_CHANCE = 0.25
type Size = 'big' | 'small'
type Elements = {
  Box: ElementConstructor<BoxProps>
  Button: ElementConstructor<ButtonProps>
  Text: ElementConstructor<TextProps>
}

let isWorking = false
let lastActiveAt = 0
let tick = 0
let turnStartedAt = 0
let lineSaidAt = -Infinity
const deck = new Deck(Math.random)
const topicCounts = new Map<Topic, number>()
const runningTasks = new Set<string>()
// Agents that are out: by id once they run in the background, else by call.
const kittensOut = new Set<string>()
let callCount = 0
let topicNow: Topic = 'start'
// Claude's reply asked something. A dialog hides her, so she skips those.
let isAsking = false
let typingUntil = 0
let contextBefore = 0
let startledAt = -Infinity
let petCount = 0
let pettedAt = -Infinity
let nextTrickAt = Infinity
let stepsLeft: Step[] = []
let stepTimer: { cancel: () => void } | null = null
let ticker: { cancel: () => void } | null = null
let isAway = false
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

// A button with nothing to draw shows its label, so there is none while she is out.
function catOnTheLeft(
  $: EngineInterface,
  elements: Elements,
  look: Look,
  size: Size,
  coat: Coat,
): RenderElement {
  const { Box } = elements
  const cat = catOf(elements, look, size, coat)

  if (size === 'big' && look.says === '' && isOut(POSES[look.pose], look.shift, WIDTH)) {
    return <Box paddingLeft={BUTTON_EDGE}>{cat}</Box>
  }

  return petButton($, elements, cat)
}

// A click on her is a pet.
function petButton($: EngineInterface, elements: Elements, cat: RenderElement): RenderElement {
  const { Button } = elements

  return (
    <Button key="pet" label="Pet Maomao" plain onPress={() => pet($)}>
      {cat}
    </Button>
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
  setSteps(isAway ? stillOf(steps) : [...steps])
  await playStep($)
}

function startTicking($: EngineInterface): void {
  ticker?.cancel()
  ticker = $.clock.every(isAway ? AWAY_TICK_MS : TICK_MS, async () => {
    await refreshLook($)
    await fillSilence($)
  })
}

async function lookAway($: EngineInterface): Promise<void> {
  isAway = true
  startTicking($)
  await (stepsLeft.length > 0 ? play($, stepsLeft) : refreshLook($))
}

async function comeBack($: EngineInterface): Promise<void> {
  if (!isAway) {
    return
  }

  isAway = false
  setSteps([])
  await planTrick($)
  startTicking($)
  await refreshLook($)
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

async function pet($: EngineInterface): Promise<void> {
  await comeBack($)
  const now = await $.clock.now()
  petCount = now - pettedAt < PET_MEMORY_MS ? petCount + 1 : 0
  pettedAt = now
  await play($, PETTINGS[petCount % PETTINGS.length] ?? [])
}

// Nobody waits for this: a key must never be slow because of her.
async function noticeTyping($: EngineInterface): Promise<void> {
  // A terminal may forget to say that somebody is back. A key says it too.
  await comeBack($)
  const now = await $.clock.now()
  const wasTyping = now < typingUntil
  typingUntil = now + TYPING_MS

  if (isWorking) {
    return
  }

  lastActiveAt = now

  if (!wasTyping) {
    await refreshLook($)
  }
}

async function momentOf($: EngineInterface): Promise<Moment> {
  const now = await $.clock.now()
  const { context, rateLimits } = await $.session.usage()
  const date = new Date(now)

  return {
    reaction: reaction !== null && now < reaction.until ? reaction.kind : null,
    isWorking,
    topic: topicNow,
    isAsking,
    isTyping: now < typingUntil,
    idleMs: now - lastActiveAt,
    contextPercent: context.percent ?? 0,
    limitPercent: Math.max(0, ...rateLimits.map(({ percentUsed }) => percentUsed)),
    tasks: runningTasks.size,
    kittens: kittensOut.size,
    hour: date.getHours(),
    day: dayOf(date),
    tick,
  }
}

async function refreshLook($: EngineInterface): Promise<void> {
  if (stepsLeft.length > 0) {
    return
  }

  // The tick moves her, so without one she sits still.
  tick += isAway ? 0 : 1
  const moment = await momentOf($)
  const isEmptied = contextBefore - moment.contextPercent >= EMPTIED_PERCENT
  contextBefore = moment.contextPercent

  if (isEmptied) {
    await play($, MOMENTS.poured)
    return
  }

  const isDue = (await $.clock.now()) >= nextTrickAt

  if (isDue && !isAway && isFreeToPlay(moment) && !(await read($, hiddenAtom))) {
    await play($, TRICKS[deck.deal('trick', TRICK_NAMES) as Trick])

    return
  }

  await show($, lookOf(moment))
}

// Only tasks she saw start: after a reload she no longer knows the older ones.
async function taskEnded($: EngineInterface, text: string): Promise<void> {
  const endings = endingsIn(text)
  const commands = endings.filter(({ id }) => runningTasks.delete(id))
  const kittens = endings.filter(({ id }) => kittensOut.delete(id))
  const catching = endingOf(commands.map(({ status }) => status))
  const homecoming = endingOf(kittens.map(({ status }) => status))

  if (catching !== null) {
    await play($, CATCHES[catching])
    return
  }

  if (homecoming !== null) {
    await play($, homecoming === 'caught' ? MOMENTS.home : MOMENTS.lost)
  }
}

type Outcome = { tool: string; command: string; topic: Topic; result: unknown; isError: boolean }

async function afterCall($: EngineInterface, outcome: Outcome): Promise<void> {
  const { tool, command, topic, result, isError } = outcome
  const id = taskStartedBy(tool, result)

  if (id !== null) {
    const waitingFor = tool === 'Agent' ? kittensOut : runningTasks
    waitingFor.add(id)
    await refreshLook($)
    return
  }

  if (tool === 'SendMessage' && !isError) {
    await play($, MOMENTS.letter)
    return
  }

  // A test run has its own reaction, and a background command has no news yet.
  const news = tool === 'Bash' && !isTestCommand(command) ? newsOf(topic, command, isError) : null
  const now = await $.clock.now()
  const isOneFrightTooMany = news === 'error' && now - startledAt < STARTLE_EVERY_MS

  if (news === null || isOneFrightTooMany) {
    return
  }

  startledAt = news === 'error' ? now : startledAt
  await play($, NEWS[news])
}

// An agent's call lasts as long as the agent, so a kitten is out meanwhile.
async function during<Result>(
  $: EngineInterface,
  tool: string,
  run: () => Promise<Result>,
): Promise<Result> {
  if (tool !== 'Agent') {
    return run()
  }

  const kitten = `call ${(callCount += 1)}`
  kittensOut.add(kitten)
  setSteps([])
  void refreshLook($).catch(() => undefined)

  try {
    return await run()
  } finally {
    kittensOut.delete(kitten)
  }
}

async function turnEnded($: EngineInterface, reason: string): Promise<void> {
  if (reason === 'aborted') {
    await play($, MOMENTS.stopped)
    return
  }

  if (reason !== 'answer') {
    await play($, MOMENTS.broken)
    return
  }

  const isLong = lastActiveAt - turnStartedAt >= LONG_TURN_MS
  const isNewsOn = stepsLeft.length > 0 || (reaction !== null && lastActiveAt < reaction.until)

  // Fresh news, such as failed tests, is the better end of a long turn.
  if (isLong && !isNewsOn) {
    await play($, MOMENTS.finished)
  }
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    await $.command.register({
      name: 'maomao',
      description: 'Pet, move or hide the cat, ask for a trick, or stop the reviews',
      argumentHint: `[coat ${COAT_NAMES.join(' | ')}] [left | right | hide | show | quiet | talk | all | events | mouse | ${TRICK_NAMES.join(' | ')}]`,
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
    isAway = (await $.state.get({ plugin: 'engine', key: 'focus' })).value === 'blurred'
    startTicking($)
    await play($, greeting(new Date(lastActiveAt).getHours()))

    return next(e)
  })

  // A terminal that does not report its focus stays `unknown`, and she keeps moving.
  on('state.set', { plugin: 'engine', key: 'focus' }, async ($, e, next) => {
    await (e.value === 'blurred' ? lookAway($) : comeBack($))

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

    if (action === 'mouse') {
      await play($, [...HOLE_PREVIEW, ...CATCHES.caught])

      return { text: 'Maomao shows you how it is done.', isTextDisplayOnly: true }
    }

    if (action === 'all') {
      await play($, SHOW)

      return { text: 'Maomao does the whole show.', isTextDisplayOnly: true }
    }

    if (action === 'events') {
      await play($, EVENT_SHOW)

      return { text: 'Maomao shows what she notices.', isTextDisplayOnly: true }
    }

    if (isTrick(action)) {
      await play($, TRICKS[action])

      return { text: 'Maomao was going to do that anyway.', isTextDisplayOnly: true }
    }

    await pet($)

    return { text: 'Maomao purrs.', isTextDisplayOnly: true }
  })

  on('turn.start', async ($, e, next) => {
    if (e.agentId === undefined) {
      turnStartedAt = await $.clock.now()
      const wasNapping = !isWorking && turnStartedAt - lastActiveAt >= NAP_AFTER_MS
      isWorking = true
      isAsking = false
      topicNow = 'start'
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
      isAsking = e.reason === 'answer' && isQuestion(e.answer)
      await turnEnded($, e.reason)
    }

    return next(e)
  })

  on('tool.call', async ($, e, next) => {
    if (e.agentId !== undefined) {
      return next(e)
    }

    const { command, file_path: path } = { ...e } as Record<string, unknown>
    const words = typeof command === 'string' ? command : ''
    const topic = topicOf(e.tool, words)
    topicNow = topic
    topicCounts.set(topic, (topicCounts.get(topic) ?? 0) + 1)
    await say($, topic, nameOf(path))
    const ran = await during($, e.tool, () => next(e))
    const { result, isError = false } = ran
    await afterCall($, { tool: e.tool, command: words, topic, result, isError })

    return ran
    // A joke must never cost a tool call. After one ran, next returns its result.
  }).catch(($, e, next) => next(e))

  // A stopped task sends no notice of its own.
  on('tool.call', { tool: 'TaskStop' }, async ($, e, next) => {
    const ran = await next(e)
    const { task_id: id } = { ...e } as Record<string, unknown>

    if (typeof id === 'string' && ran.isError !== true) {
      runningTasks.delete(id)
      kittensOut.delete(id)
      await refreshLook($)
    }

    return ran
  }).catch(($, e, next) => next(e))

  on('prompt.submit', async ($, e, next) => {
    if (e.origin.kind === 'task-notification') {
      await taskEnded($, e.text)
    }

    const feeling = e.origin.kind === 'composer' && !e.command ? feelingOf(e.text) : null

    if (feeling !== null) {
      await play($, FEELINGS[feeling])
    }

    return next(e)
    // Nor may she hold back a message.
  }).catch(($, e, next) => next(e))

  // Somebody types. She sees that, never what.
  on('prompt.edit', async ($, e, next) => {
    void noticeTyping($).catch(() => undefined)

    return next(e)
    // A key must never be lost.
  }).catch(($, e, next) => next(e))

  on('session.receive', async ($, e, next) => {
    if (e.origin.kind === 'peer') {
      await play($, MOMENTS.letter)
    }

    return next(e)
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
    const size = sizeFor(e.props.bodyColumns - taken - BUTTON_EDGE)

    if (isHidden || side !== 'left' || e.props.hasSurvey || size === null) {
      return next(e)
    }

    const elements = $.ui.resolve(e)
    const { Box } = elements
    const look = await read($, lookAtom)
    const coat = await read($, coatAtom)

    return (
      <Box flexDirection="row" alignItems="flex-end" columnGap={GAP}>
        {catOnTheLeft($, elements, look, size, coat)}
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

    // This slot takes no buttons, so here only the command pets her.
    return catOf($.ui.resolve(e), look, size, coat)
  })
}
