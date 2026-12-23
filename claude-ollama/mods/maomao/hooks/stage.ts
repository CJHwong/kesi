import type { Run } from './art'
import type { Shade } from './coats'

const BLANK = ' '
const MARGIN = 1

type Cell = readonly [glyph: string, shade?: Shade, background?: Shade]

function cellsOf(row: readonly Run[], width: number): Cell[] {
  const cells = row.flatMap(([text, ...shades]) =>
    [...text].map((glyph): Cell => [glyph, ...shades]),
  )
  const missing = Math.max(0, width - cells.length)

  return [...cells, ...Array.from({ length: missing }, (): Cell => [BLANK])]
}

function runsOf(cells: Cell[]): Run[] {
  const runs: [string, Shade?, Shade?][] = []

  for (const [glyph, shade, background] of cells) {
    const last = runs.at(-1)

    if (last !== undefined && last[1] === shade && last[2] === background) {
      last[0] += glyph
      continue
    }

    runs.push([glyph, shade, background])
  }

  return runs
}

// Moves a row sideways behind the edges of his space, which stays `width` wide.
export function slide(row: readonly Run[], shift: number, width: number): Run[] {
  const cells = cellsOf(row, width)

  return runsOf(cells.map((_, column): Cell => cells[column - shift] ?? [BLANK]))
}

// Whether she is behind the edge as a whole.
export function isOut(rows: readonly (readonly Run[])[], shift: number, width: number): boolean {
  return rows.every(row => slide(row, shift, width).every(([text]) => text.trim() === ''))
}

export type Speech = { before: Run[]; says: string; after: Run[] }

// He speaks in the widest gap of the row, next to his ears on either side.
export function addSpeech(row: readonly Run[], says: string, width: number): Speech {
  const cells = cellsOf(row, width)
  const gap = widestGap(cells)
  const isRightOfHim = gap.start > 0
  const room = Math.max(0, gap.length - MARGIN)
  const shown = [...says].slice(0, room).join('')
  const start = isRightOfHim ? gap.start + MARGIN : gap.length - MARGIN - shown.length
  const from = shown === '' ? width : start

  return {
    before: runsOf(cells.slice(0, from)),
    says: shown,
    after: runsOf(cells.slice(from + shown.length)),
  }
}

function widestGap(cells: Cell[]): { start: number; length: number } {
  let widest = { start: 0, length: 0 }
  let start = 0

  cells.forEach(([glyph], column) => {
    if (glyph !== BLANK) {
      start = column + 1
      return
    }

    const length = column + 1 - start
    widest = length > widest.length ? { start, length } : widest
  })

  return widest
}
