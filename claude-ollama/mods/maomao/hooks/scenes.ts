import type { Look, Pose } from '../types'
import type { Topic } from './grumbles'
import type { Day, News } from './senses'
import { loop, step, walkIn } from './steps'
import type { Step } from './steps'
import type { Feeling } from './words'

// What she does for as long as something lasts, one pose per tick.
export const WORK: Partial<Record<Topic, readonly Pose[]>> = {
  read: ['read1', 'read1', 'read2', 'read1'],
  edit: ['type1', 'type2'],
  create: ['type1', 'type2'],
  search: ['sniff1', 'sniff2'],
  test: ['lab1', 'lab2'],
  web: ['web1', 'web2'],
  install: ['unpack1', 'unpack2'],
  remove: ['tidy1', 'tidy2'],
  start: ['think1', 'think2'],
}
export const KITTENS: readonly (readonly Pose[])[] = [
  ['kittenA1', 'kittenA2'],
  ['kittenB1', 'kittenB2'],
  ['kittenC1', 'kittenC2'],
]
export const LASTING = {
  asking: ['ask1', 'ask2'],
  typing: ['perk1', 'perk1', 'perk2'],
  full: ['full1', 'full2'],
  hungry: ['bowl1', 'bowl2'],
  moon: ['moon1', 'moon1', 'moon2'],
  coffee: ['coffee1', 'coffee2'],
  dream: ['dream1', 'dream1', 'dream2', 'dream2'],
} satisfies Record<string, readonly Pose[]>
export const FESTIVE: Record<Day, readonly Pose[]> = {
  christmas: ['santa1', 'santa1', 'santa2'],
  newYear: ['firework1', 'firework2', 'firework3', 'calm', 'calm'],
  lunarNewYear: ['envelope1', 'envelope2'],
  halloween: ['pumpkin1', 'pumpkin2'],
}

// What she does once, when something happens.
export const NEWS: Record<News, Step[]> = {
  commit: [step('stamp1', 500), step('stamp2', 500), step('stamp1', 400), step('stamp2', 2200, 'signed')],
  push: [step('rocket1', 1100, 'liftoff'), step('rocket2', 450), step('rocket3', 700), step('happy', 1500, 'bye bye')],
  merge: loop(['crown1', 'crown2'], 14, 450, 'merged!'),
  error: [step('startle', 1600, 'eek!'), step('left', 500), step('right', 500), step('calm', 900, 'was that me?')],
}
export const FEELINGS: Record<Feeling, Step[]> = {
  thanked: loop(['purr1', 'purr2'], 14, 420, 'purrrr'),
  scolded: [...loop(['sulk1', 'sulk2'], 12, 420, 'hmpf'), step('left', 900, 'fine.')],
  sorry: [step('left', 1200, 'hm.'), step('slow1', 700), step('slow2', 1300), step('happy', 1500, 'forgiven')],
  adored: [...loop(['cute1', 'cute2'], 8, 420, 'I know'), step('happy', 1200, 'hehe')],
  laughed: loop(['happy', 'calm'], 8, 350, 'hehe'),
  greeted: [step('blink', 300), step('happy', 1800, 'hi hi'), step('calm', 900)],
  leaving: [step('yawn', 1300, 'night'), ...loop(['loaf1', 'loaf2'], 6, 900, 'night')],
}
export const MOMENTS = {
  stopped: [step('frozen', 2200, 'ok, ok'), step('calm', 1200, 'did nothing')],
  broken: [step('startle', 2400, 'not me')],
  finished: loop(['proud1', 'proud2'], 14, 450, 'done!'),
  letter: loop(['letter1', 'letter2'], 12, 420, 'mail'),
  poured: [...loop(['jar1', 'jar2'], 6, 450, 'squeeze'), step('jar3', 1800, 'so much room'), step('stretch', 1200)],
  home: [step('kittenHome', 4500, 'welcome back')],
  lost: [step('startle', 900), step('kittenHome', 4500, 'poor thing')],
} satisfies Record<string, Step[]>

// One pet is love. More of them in a row test it.
export const PETTINGS: readonly Step[][] = [
  [step('happy', 2500, 'purr')],
  loop(['purr1', 'purr2'], 8, 420, 'purrrr'),
  [step('slow1', 600), step('slow2', 1600, 'more')],
  [step('left', 700), step('badSmirk', 1500, 'careful')],
  [step('hurt', 1400, 'enough!'), ...loop(['sulk1', 'sulk2'], 10, 420, 'hmpf')],
]

const MORNING = { from: 6, to: 10 }
const EVENING = 22

export function greeting(hour: number): Step[] {
  const isMorning = hour >= MORNING.from && hour < MORNING.to
  const words = isMorning ? 'morning' : hour >= EVENING || hour < MORNING.from ? 'still up?' : 'you again'

  return [...walkIn(), step('blink', 300), step('calm', 1600, words)]
}

export function lastingLook(poses: readonly Pose[], tick: number, says = ''): Look {
  const { ms: _, ...look } = step(poses[tick % poses.length] ?? 'calm', 0, says)

  return look
}

// What an idle cat sits like: the calendar first, then the clock.
export function idlePoses(day: Day | null, hour: number): readonly Pose[] | null {
  if (day !== null) {
    return FESTIVE[day]
  }

  if (hour >= MORNING.from && hour < MORNING.to) {
    return LASTING.coffee
  }

  return hour >= EVENING || hour < MORNING.from ? LASTING.moon : null
}

type Told = readonly [name: string, steps: Step[]]

const lasting = (name: string, poses: readonly Pose[]): Told => [name, loop([...poses], 4, 600)]
const EVENTS: readonly Told[] = [
  ...Object.entries(WORK).map(([name, poses]) => lasting(name, poses)),
  ...KITTENS.map((poses, index) => lasting(`agents: ${index + 1}`, poses)),
  ...Object.entries(LASTING).map(([name, poses]) => lasting(name, poses)),
  ...Object.entries(FESTIVE).map(([name, poses]) => lasting(name, poses)),
  ...Object.entries({ ...NEWS, ...FEELINGS, ...MOMENTS }),
]

// Every event she knows, each after its name.
export const EVENT_SHOW: Step[] = EVENTS.flatMap(([name, steps]) => [
  step('calm', 1000, name),
  ...steps,
])
