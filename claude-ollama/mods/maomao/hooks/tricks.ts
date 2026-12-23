import type { Look, Pose } from '../types'

export type Step = Look & { ms: number }

export const WIDTH = 26
const STRIDE = 2
const LEAP = 5
const STEP_MS = 180
const LEAP_MS = 110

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

function step(pose: Pose, ms: number, says = '', shift = 0): Step {
  return { pose, face: FACES[pose] ?? '(o.o)', says, shift, ms }
}

// Plays the poses in turn until `count` steps are done.
function loop(poses: Pose[], count: number, ms: number, says = ''): Step[] {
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

const STEPS: Pose[] = ['walk1', 'walk2', 'walk3', 'walk4']
const STEPS_LEFT: Pose[] = ['walk1L', 'walk2L', 'walk3L', 'walk4L']
const LEAPS: Pose[] = ['run1', 'run2']
const LEAPS_LEFT: Pose[] = ['run1L', 'run2L']
const walk = (poses: Pose[], from: number, to: number) =>
  move(poses, { from, to, stride: STRIDE, ms: STEP_MS })
const run = (poses: Pose[], from: number, to: number) =>
  move(poses, { from, to, stride: LEAP, ms: LEAP_MS })
const away = (ms: number) => step('calm', ms, '', WIDTH)

// He may speak only where the first row leaves room; a test checks every step.
export const TRICKS = {
  walk: [
    ...walk(STEPS, 0, WIDTH),
    away(2500),
    ...walk(STEPS_LEFT, WIDTH, 0),
    step('calm', 1500, 'forgot why'),
  ],
  zoom: [
    step('right', 500),
    ...run(LEAPS, 0, WIDTH),
    away(300),
    ...run(LEAPS_LEFT, WIDTH, -WIDTH),
    away(300),
    ...run(LEAPS, -WIDTH, WIDTH),
    away(700),
    ...walk(STEPS_LEFT, WIDTH, 0),
    step('calm', 1500, 'what?'),
  ],
  scratch: [...loop(['scratch1', 'scratch2'], 14, 130, 'scritch'), step('happy', 1200, 'better')],
  poop: [
    step('right', 700),
    step('squat', 1600, "don't look"),
    ...loop(['strain1', 'strain2'], 12, 140, 'hnnng'),
    step('plop', 1300, 'plop'),
    ...loop(['bury1', 'bury2'], 8, 170),
    ...loop(['flee1', 'flee2', 'flee3'], 3, LEAP_MS),
    ...loop(['pile1', 'pile2'], 7, 400, 'your turn'),
    ...walk(STEPS_LEFT, WIDTH, 0),
    step('calm', 1800, 'it was you'),
  ],
  wash: [...loop(['lick1', 'lick2'], 10, 320), step('calm', 1200, 'flawless')],
  stretch: [
    step('yawn', 1300),
    step('stretch', 1800, 'mrrrp'),
    step('blink', 500),
    step('calm', 600),
  ],
  knead: loop(['knead1', 'knead2'], 14, 300, 'biscuits'),
  mug: [
    step('mug', 1000),
    step('mugPaw', 800),
    step('mugEye', 1300, 'watch this'),
    step('mugPaw', 500),
    step('mugEye', 900, '...'),
    step('mugPush', 300),
    step('mugGone', 1400, 'crash'),
    step('blink', 400),
    step('calm', 1400, 'gravity.'),
  ],
  hairball: [
    ...loop(['hack1', 'hack2'], 10, 240, 'hck hck'),
    step('hairball', 2200, 'for you'),
  ],
  hunt: [
    ...loop(['stalk1', 'stalk2'], 12, 170),
    step('pounce', 350),
    step('left', 700, 'where'),
    step('right', 700, 'where'),
    step('calm', 1200, 'I let it go'),
  ],
  cute: [
    ...loop(['cute1', 'cute2'], 8, 420, 'please?'),
    ...loop(['cute1', 'cute2'], 4, 420, 'snack?'),
    step('happy', 1200, 'hehe'),
  ],
  bad: [
    step('badRight', 1000),
    step('badLeft', 800, 'nobody?'),
    step('badRight', 900, 'good.'),
    step('badSmirk', 1100, 'heh.'),
    ...loop(['badBrow', 'badSmirk'], 6, 220, 'heh heh'),
    step('badSmirk', 1700, 'your chair'),
    step('calm', 1400, 'what?'),
  ],
  box: [
    step('box', 1200),
    step('boxEars', 700),
    step('boxEyes', 900),
    step('boxLeft', 600),
    step('boxRight', 600),
    step('boxEyes', 1500, 'my box'),
    step('boxEars', 400),
    step('box', 1200),
    step('boxEyes', 1200, 'no.'),
  ],
  butt: loop(['rear1', 'rear2'], 6, 500, 'enjoy').map(rear => ({ ...rear, shift: -7 })),
} satisfies Record<string, Step[]>

export type Trick = keyof typeof TRICKS

export const TRICK_NAMES = Object.keys(TRICKS) as Trick[]

// Every trick in turn, each after its name.
export const SHOW: Step[] = TRICK_NAMES.flatMap(name => [
  step('calm', 1000, name),
  ...TRICKS[name],
])

export function isTrick(name: string): name is Trick {
  return Object.hasOwn(TRICKS, name)
}
