import type { Topic } from './grumbles'

export type News = 'commit' | 'push' | 'merge' | 'error'
export type Day = 'christmas' | 'newYear' | 'lunarNewYear' | 'halloween'

// A reply that ends with a question waits for the person.
export function isQuestion(answer: string): boolean {
  return /[?？][\s*_)"'」]*$/.test(answer)
}

const MERGE = /(?:^|[;&|\n]\s*)gh\s+pr\s+merge\b/

export function newsOf(topic: Topic, command: string, isError: boolean): News | null {
  if (isError) {
    return 'error'
  }

  if (MERGE.test(command)) {
    return 'merge'
  }

  return topic === 'commit' || topic === 'push' ? topic : null
}

const LUNAR = new Intl.DateTimeFormat('en-u-ca-chinese', { month: 'numeric', day: 'numeric' })

export function dayOf(date: Date): Day | null {
  const day = `${date.getMonth() + 1}-${date.getDate()}`
  const fixed: Record<string, Day> = {
    '12-24': 'christmas',
    '12-25': 'christmas',
    '12-31': 'newYear',
    '1-1': 'newYear',
    '10-31': 'halloween',
  }
  const parts = LUNAR.formatToParts(date)
  const numberOf = (type: string) => parts.find(part => part.type === type)?.value
  const isLunarNewYear = numberOf('month') === '1' && Number(numberOf('day')) <= 5

  return fixed[day] ?? (isLunarNewYear ? 'lunarNewYear' : null)
}
