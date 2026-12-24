export type Card = {
  goal: string
  done: string[]
  open: string[]
  needsYou: string[]
}
export type CardState = {
  card: Card | null
  // The last message the card covers, so an update reads only newer ones.
  coveredUntil: string | null
  updatedAt: number | null
  isUpdating: boolean
  problem: string | null
  // What Haiku read and wrote for this card, all updates together.
  tokens: number
}
// What a command did. `at` is when it returned.
export type Deed = {
  at: number
  mark: string
  what: string
  // Each thing by name, when `what` only counts them.
  names: string[]
  byAgent: boolean
  // The command failed. A later step can be the cause, so this one may have worked.
  isUnsure: boolean
}
// Something made outside the project, or a worktree or branch of it.
export type Made = { kind: 'file' | 'folder' | 'worktree' | 'branch'; name: string; repo?: string }
export type Ledger = { deeds: Deed[]; made: Made[]; isLong: boolean }
export type Activity = { label: string; startedAt: number }

declare module 'claude-code' {
  interface PluginState {
    'status-card': {
      state: Shaped<CardState>
      activity: Shaped<Activity | null>
      ledger: Shaped<Ledger>
      // What other sessions left behind in this project.
      earlier: Shaped<Made[]>
    }
  }
}
