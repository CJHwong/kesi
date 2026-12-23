import { away, LEAP_MS, LEAPS, LEAPS_LEFT, loop, run, step, STEPS, STEPS_LEFT, walk, WIDTH } from './steps'
import type { Step } from './steps'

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
    ...loop(['stalk1', 'stalk2'], 4, 300),
    ...loop(['wiggle1', 'wiggle2'], 14, 130, 'wiggle'),
    step('wiggle1', 500),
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
  butterfly: [
    ...loop(['butterfly1', 'butterfly2'], 10, 320),
    step('butterfly3', 2600, "don't move"),
    ...loop(['butterfly1', 'butterfly2'], 4, 260, 'come back'),
  ],
  yarn: [
    ...loop(['yarn1', 'yarn2'], 10, 280),
    step('yarn3', 2400, 'I meant that'),
  ],
  chase: [...loop(['chase1', 'chase2', 'chase3', 'chase4'], 20, 130), step('blink', 900, 'dizzy')],
  loaf: loop(['loaf1', 'loaf2'], 10, 900, 'loaf'),
  fish: loop(['fish1', 'fish1', 'fish2', 'fish2'], 14, 550, 'dinner?'),
  keyboard: [step('sit1', 1200), step('sit2', 300), step('sit1', 700), step('sit2', 300), step('sit1', 2200, 'helping')],
  slow: [step('slow1', 900), step('slow2', 1300), step('slow1', 700), step('happy', 1200, 'I like you')],
  sneeze: [step('sneeze1', 900, 'ah'), step('sneeze1', 500, 'ah ah'), step('sneeze2', 700, 'tchoo'), step('blink', 700)],
  bat: loop(['bat1', 'bat2'], 12, 300, 'got you'),
  butt: loop(['rear1', 'rear2'], 6, 500, 'enjoy').map(rear => ({ ...rear, shift: -7 })),
} satisfies Record<string, Step[]>

// How a background task ended. Never dealt as a trick: a mouse always means news.
export const CATCHES = {
  caught: [step('holePeek', 700, 'shh'), ...loop(['aim1', 'aim2'], 12, 130), step('aim1', 400), step('pounce', 350), ...loop(['caught1', 'caught2'], 24, 500, 'got it')],
  escaped: [...loop(['hack1', 'hack2'], 6, 240, 'hck'), step('hairball', 12_000, 'it failed')],
} satisfies Record<string, Step[]>

export const HOLE_PREVIEW: Step[] = loop(['hole1', 'hole2'], 6, 600, '1 running')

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
