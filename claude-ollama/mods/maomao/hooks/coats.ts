import type { Coat } from '../types'

// Claude Code rounds these to 256 colors inside tmux. Each one stays close to
// itself there; check that before you change a color. No part of a coat may be as
// dark as a dark terminal, or its outline disappears.
const PROPS = {
  dung: '#643214',
  dungLight: '#a04c14',
  carton: '#d2a03c',
  sand: '#d7d7af',
  mug: '#d73c32',
  laser: '#ff0000',
  stink: '#5faf00',
  mouse: '#b2b2b2',
  paper: '#eeeeee',
  gold: '#ffd700',
  steel: '#8787af',
  leaf: '#5faf5f',
  sky: '#5fafd7',
  flame: '#ff8700',
}
const TABBY = {
  fur: '#9b7a48',
  stripe: '#585858',
  shade: '#303030',
  cream: '#f0d8a8',
  belly: '#d7a064',
  eye: '#8cc8a0',
  pupil: '#1c1c1c',
  nose: '#c87864',
}

export type Shade = keyof typeof PROPS | keyof typeof TABBY

export const COATS: Record<Coat, Record<Shade, string>> = {
  tabby: { ...PROPS, ...TABBY },
  ginger: {
    ...PROPS,
    ...TABBY,
    fur: '#d77d19',
    stripe: '#a04c14',
    shade: '#643214',
    cream: '#fad7a5',
    belly: '#fad7a5',
    eye: '#7dcd46',
    nose: '#f0788c',
  },
  silver: {
    ...PROPS,
    ...TABBY,
    fur: '#a8a8a8',
    stripe: '#626262',
    shade: '#3a3a3a',
    cream: '#eeeeee',
    belly: '#d0d0d0',
    eye: '#7dcd46',
    nose: '#d2828c',
  },
  black: {
    ...PROPS,
    ...TABBY,
    fur: '#4e4e4e',
    stripe: '#626262',
    shade: '#1c1c1c',
    cream: '#767676',
    belly: '#626262',
    eye: '#ffd700',
    nose: '#8c5a5a',
    pupil: '#121212',
  },
  tuxedo: {
    ...PROPS,
    ...TABBY,
    fur: '#4e4e4e',
    stripe: '#5a5a5a',
    shade: '#1c1c1c',
    cream: '#ffffff',
    belly: '#eeeeee',
    eye: '#7dcd46',
    nose: '#f0788c',
    pupil: '#121212',
  },
  snow: {
    ...PROPS,
    ...TABBY,
    fur: '#eeeeee',
    stripe: '#c6c6c6',
    shade: '#8a8a8a',
    cream: '#ffffff',
    belly: '#ffffff',
    eye: '#5faff0',
    // White paper would vanish in white fur.
    paper: '#afd7ff',
    nose: '#f0788c',
  },
  pink: {
    ...PROPS,
    ...TABBY,
    fur: '#f08cc8',
    stripe: '#c8468c',
    shade: '#82325a',
    cream: '#ffd7f0',
    belly: '#ffbee6',
    eye: '#5fd7d7',
    nose: '#f03c78',
  },
}

export const COAT_NAMES = Object.keys(COATS) as Coat[]

export function isCoat(name: unknown): name is Coat {
  return typeof name === 'string' && Object.hasOwn(COATS, name)
}

export function coatAfter(coat: Coat): Coat {
  return COAT_NAMES[(COAT_NAMES.indexOf(coat) + 1) % COAT_NAMES.length] ?? 'tabby'
}
