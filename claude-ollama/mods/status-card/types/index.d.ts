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
export type Activity = { label: string; startedAt: number }

declare module 'claude-code' {
  interface PluginState {
    'status-card': {
      state: Shaped<CardState>
      activity: Shaped<Activity | null>
    }
  }
}
