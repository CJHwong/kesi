import type { Look, Pose } from '../types'
import type { Topic } from './grumbles'
import { idlePoses, KITTENS, lastingLook, LASTING, WORK } from './scenes'
import type { Day } from './senses'

export type Reaction = 'passed' | 'failed'
export type Moment = {
  reaction: Reaction | null
  isWorking: boolean
  // What the last tool call was about.
  topic: Topic
  isAsking: boolean
  isTyping: boolean
  idleMs: number
  contextPercent: number
  // The fullest usage limit of the account.
  limitPercent: number
  // Background commands that still run, and agents that are out.
  tasks: number
  kittens: number
  hour: number
  day: Day | null
  // Counts ticks, so she moves.
  tick: number
}

export const NAP_AFTER_MS = 5 * 60_000
const FULL_PERCENT = 70
const HUNGRY_PERCENT = 90
const BEDTIME = { from: 1, to: 6 }
// Ticks she gives to one of two things before she turns to the other.
const TURN_TICKS = 8
const SEASON_TICKS = 20

const REACTIONS: Record<Reaction, Look> = {
  passed: { pose: 'happy', face: '(^o^)', says: 'tests pass!', shift: 0 },
  failed: { pose: 'hurt', face: '(>.<)', says: 'ow. tests.', shift: 0 },
}
const WATCHING: readonly Pose[] = ['calm', 'left', 'left', 'calm', 'right', 'right', 'blink']
const HOLE: readonly Pose[] = ['hole1', 'hole2', 'hole1', 'hole2', 'hole1', 'holePeek']
const BREATHING: readonly Pose[] = ['nap', 'nap', 'napOut', 'napOut']
const SITTING: readonly Pose[] = ['calm', 'calm', 'calm', 'calm', 'calm', 'calm', 'calm', 'blink']

function isInTurn(tick: number, ticks: number): boolean {
  return Math.floor(tick / ticks) % 2 === 0
}

function isBedtime(hour: number): boolean {
  return hour >= BEDTIME.from && hour < BEDTIME.to
}

// She plays only when nothing else asks for her.
export function isFreeToPlay(moment: Moment): boolean {
  const isResting =
    isBedtime(moment.hour) ||
    moment.idleMs >= NAP_AFTER_MS ||
    moment.contextPercent >= FULL_PERCENT ||
    moment.limitPercent >= HUNGRY_PERCENT
  const isBusy =
    moment.reaction !== null ||
    moment.tasks + moment.kittens > 0 ||
    moment.isAsking ||
    moment.isTyping

  return !isBusy && (moment.isWorking || !isResting)
}

// Somebody is out or something runs: she waits, and says how many.
function waitingLook({ tasks, kittens, tick }: Moment): Look | null {
  const isAtHole = tasks > 0 && (kittens === 0 || isInTurn(tick, TURN_TICKS))

  if (isAtHole) {
    return lastingLook(HOLE, tick, `${Math.min(tasks, 99)} running`)
  }

  const family = KITTENS[Math.min(kittens, KITTENS.length) - 1]

  return family === undefined ? null : lastingLook(family, tick, `${Math.min(kittens, 99)} out`)
}

function idleLook(moment: Moment): Look {
  const { hour, day, tick, contextPercent, limitPercent } = moment

  if (moment.idleMs >= NAP_AFTER_MS) {
    return isInTurn(tick, TURN_TICKS)
      ? lastingLook(BREATHING, tick, 'zzz')
      : lastingLook(LASTING.dream, tick)
  }

  if (limitPercent >= HUNGRY_PERCENT) {
    return lastingLook(LASTING.hungry, tick, `limit ${Math.round(limitPercent)}%`)
  }

  if (contextPercent >= FULL_PERCENT) {
    return lastingLook(LASTING.full, tick, `context ${Math.round(contextPercent)}%`)
  }

  if (isBedtime(hour)) {
    return lastingLook(BREATHING, tick, 'go to bed')
  }

  const special = idlePoses(day, hour)
  // A hat stays on. Everything else takes turns with just sitting there.
  const isShown = day === 'christmas' || isInTurn(tick, SEASON_TICKS)

  return lastingLook(special !== null && isShown ? special : SITTING, tick)
}

// The first that applies: news, then you, then what runs, then what goes on.
export function lookOf(moment: Moment): Look {
  const { reaction, isWorking, tick } = moment

  if (reaction !== null) {
    return REACTIONS[reaction]
  }

  // Typing is the answer she waits for, so it comes first.
  if (moment.isTyping && !isWorking) {
    return lastingLook(LASTING.typing, tick)
  }

  if (moment.isAsking) {
    return lastingLook(LASTING.asking, tick, 'your turn')
  }

  const waiting = waitingLook(moment)

  const work = isWorking ? WORK[moment.topic] : undefined

  // A server can run all day, so she also looks at work that has a scene.
  if (waiting !== null && (work === undefined || isInTurn(tick, TURN_TICKS * 2))) {
    return waiting
  }

  return isWorking ? lastingLook(work ?? WATCHING, tick) : idleLook(moment)
}

// A runner at the start of a command or after && ; | and not in a quoted text.
const TEST_COMMAND =
  /(?:^|[;&|]\s*|\s(?:run|exec|-m)\s+|\b(?:uvx|npx|bunx)\s+)(?:pytest|jest|vitest|behave|(?:npm|pnpm|yarn|bun|go|cargo)\s+(?:run\s+)?test|\S*\brun-[\w-]*(?:tests?|ut)\.sh)\b|\bplugin test\b/
const FAILED_COUNT = /\b[1-9]\d* (?:fail(?:ed|ures?|ing)?|errors?)\b/i
const PASSED_COUNT = /\b[1-9]\d* pass(?:ed|ing)?\b|^ok\s|test result: ok/im

export function isTestCommand(command: string): boolean {
  return TEST_COMMAND.test(command)
}

// Counts decide, not the exit code: `pytest | tail` always exits with 0.
export function reactionTo(
  command: string,
  output: string,
): 'passed' | 'failed' | null {
  if (!isTestCommand(command)) {
    return null
  }

  if (FAILED_COUNT.test(output)) {
    return 'failed'
  }

  return PASSED_COUNT.test(output) ? 'passed' : null
}
