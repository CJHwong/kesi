import type { Look } from '../types'

export type Reaction = 'passed' | 'failed' | 'petted'
export type Moment = {
  reaction: Reaction | null
  isWorking: boolean
  idleMs: number
  contextPercent: number
  hour: number
  // Counts ticks, so he moves while Claude works.
  tick: number
}

export const NAP_AFTER_MS = 5 * 60_000
const HOT_PERCENT = 70
const BEDTIME = { from: 1, to: 6 }

const REACTIONS: Record<Reaction, Look> = {
  passed: { pose: 'happy', face: '(^o^)', says: 'tests pass!', shift: 0 },
  failed: { pose: 'hurt', face: '(>.<)', says: 'ow. tests.', shift: 0 },
  petted: { pose: 'happy', face: '(^.^)', says: 'purr', shift: 0 },
}
const CALM: Look = { pose: 'calm', face: '(o.o)', says: '', shift: 0 }
const BLINK: Look = { pose: 'blink', face: '(-.-)', says: '', shift: 0 }
const LEFT: Look = { pose: 'left', face: '(<.<)', says: '', shift: 0 }
const RIGHT: Look = { pose: 'right', face: '(>.>)', says: '', shift: 0 }
const WATCHING = [CALM, LEFT, LEFT, CALM, RIGHT, RIGHT, BLINK]
const SITTING = [CALM, CALM, CALM, CALM, CALM, CALM, CALM, BLINK]

function frameOf(frames: Look[], tick: number): Look {
  return frames[tick % frames.length] ?? CALM
}

// He plays only when nothing else is on his face.
export function isFreeToPlay(moment: Moment): boolean {
  const isAsleep = moment.hour >= BEDTIME.from && moment.hour < BEDTIME.to
  const isNapping = !moment.isWorking && moment.idleMs >= NAP_AFTER_MS

  return (
    moment.reaction === null &&
    moment.contextPercent < HOT_PERCENT &&
    !isAsleep &&
    !isNapping
  )
}

// The first that applies: news, then warnings, then what goes on now.
export function lookOf(moment: Moment): Look {
  if (moment.reaction !== null) {
    return REACTIONS[moment.reaction]
  }

  // He breathes slower than he looks around.
  const isBreathingOut = moment.tick % 4 >= 2
  const asleep = isBreathingOut ? 'napOut' : 'nap'

  if (moment.contextPercent >= HOT_PERCENT) {
    const says = `context ${Math.round(moment.contextPercent)}%`

    return { pose: 'hurt', face: '(;o.o)', says, shift: 0 }
  }

  if (moment.hour >= BEDTIME.from && moment.hour < BEDTIME.to) {
    return { pose: asleep, face: '(-_-)', says: 'go to bed', shift: 0 }
  }

  if (moment.isWorking) {
    return frameOf(WATCHING, moment.tick)
  }

  return moment.idleMs >= NAP_AFTER_MS
    ? { pose: asleep, face: '(-.-)', says: 'zzz', shift: 0 }
    : frameOf(SITTING, moment.tick)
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
