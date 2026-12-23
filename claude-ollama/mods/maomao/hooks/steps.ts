import type { Look, Pose } from '../types'

export type Step = Look & { ms: number }

export const WIDTH = 26
const STRIDE = 2
const LEAP = 5
const STEP_MS = 180
export const LEAP_MS = 110

// The small cat has a face only, so a pose that changes his face names it here.
const FACES: Partial<Record<Pose, string>> = {
  blink: '(-.-)',
  happy: '(^.^)',
  left: '(<.<)',
  right: '(>.>)',
  hurt: '(>.<)',
  stretch: '(-o-)',
  yawn: '(-O-)',
  strain1: '(>_<)',
  strain2: '(>.<)',
  plop: '(-.-)',
  scratch1: '(-.-)',
  scratch2: '(>.<)',
  lick1: '(-.-)',
  lick2: '(^q^)',
  knead1: '(^.^)',
  knead2: '(^-^)',
  cute1: '(o w o)',
  cute2: '(O w O)',
  badLeft: '(¬_¬)',
  badRight: '(¬_¬)',
  badSmirk: '(¬‿¬)',
  badBrow: '(¬‿~)',
  hole1: '(o.o) n',
  hole2: '(o.o) n',
  holePeek: '(O.O) n',
  caught1: '(^.^)~',
  caught2: '(^.^)-',
  box: '[___]',
  boxEars: '[^_^]',
  boxEyes: '[o.o]',
  boxLeft: '[<.<]',
  boxRight: '[>.>]',
  hack1: '(-_-)',
  hack2: '(>O<)',
  mug: '(>.>)',
  mugPaw: '(>.>)',
  rear1: '( * )',
  rear2: '( * )',
}

// A scene has one small face for all its poses.
const SCENE_FACES: Record<string, string> = {
  read: '(o-o)',
  type: '(o.o)=',
  sniff: '(o.o)Q',
  lab: '(0.0)',
  web: '(o.o)O',
  unpack: '(o.o)[]',
  think: '(-.o)',
  tidy: '(o.o)/',
  wiggle: '(0.0)~',
  aim: '(0.0) n',
  stamp: '(-.-)_',
  crown: 'w(^.^)w',
  startle: '(O_O)',
  frozen: '(O.O)',
  proud: '(^.^)Y',
  sulk: '(   )',
  purr: '(^.^)3',
  kittenA: '(o.o).',
  kittenB: '(o.o)..',
  kittenC: '(o.o)...',
  kittenHome: '(^.^).',
  letter: '(o.o)[]',
  ask: '(o.o)/',
  perk: '(O.O)',
  bat: '(o.o)|',
  jar: '[(..)]',
  full: '((oo))',
  bowl: '(o.o)_',
  moon: '(-.o)C',
  coffee: '(-.-)u',
  santa: '<(o.o)',
  envelope: '(o.o)$',
  pumpkin: '(o.o)@',
  butterfly: '(o.o)%',
  yarn: '(o.o)o',
  chase: '(@.@)',
  loaf: '(-.-)',
  fish: '(o.o)O',
  sit: '(o.o)',
  slow: '(-.-)',
  sneeze: '(>o<)',
  dream: '(-.-)z',
  rocket: '(o.o)^',
  firework: '(o.o)*',
}

export function step(pose: Pose, ms: number, says = '', shift = 0): Step {
  return { pose, face: FACES[pose] ?? SCENE_FACES[pose.replace(/\d$/, '')] ?? '(o.o)', says, shift, ms }
}

// Plays the poses in turn until `count` steps are done.
export function loop(poses: Pose[], count: number, ms: number, says = ''): Step[] {
  return Array.from({ length: count }, (_, index) =>
    step(poses[index % poses.length] ?? 'calm', ms, says),
  )
}

type Path = { from: number; to: number; stride: number; ms: number }

function move(poses: Pose[], { from, to, stride, ms }: Path): Step[] {
  const count = Math.ceil(Math.abs(to - from) / stride)
  const direction = Math.sign(to - from)

  return Array.from({ length: count + 1 }, (_, index) => {
    const way = Math.min(index * stride, Math.abs(to - from))

    return step(poses[index % poses.length] ?? 'calm', ms, '', from + direction * way)
  })
}

export const STEPS: Pose[] = ['walk1', 'walk2', 'walk3', 'walk4']
export const STEPS_LEFT: Pose[] = ['walk1L', 'walk2L', 'walk3L', 'walk4L']
export const LEAPS: Pose[] = ['run1', 'run2']
export const LEAPS_LEFT: Pose[] = ['run1L', 'run2L']
export const walk = (poses: Pose[], from: number, to: number) =>
  move(poses, { from, to, stride: STRIDE, ms: STEP_MS })
export const run = (poses: Pose[], from: number, to: number) =>
  move(poses, { from, to, stride: LEAP, ms: LEAP_MS })
export const away = (ms: number) => step('calm', ms, '', WIDTH)

// From behind the left edge to her place.
export function walkIn(): Step[] {
  return walk(STEPS, -WIDTH, 0)
}

const HELD_MS = 8000

// A scene for nobody in front: its last words, held, and no movement.
export function stillOf(steps: readonly Step[]): Step[] {
  const told = steps.findLast(({ says }) => says !== '')

  return told === undefined ? [] : [{ ...told, shift: 0, ms: HELD_MS }]
}
