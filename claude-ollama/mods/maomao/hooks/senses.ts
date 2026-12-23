import type { Topic } from './grumbles'

export type Feeling = 'thanked' | 'scolded'
export type News = 'commit' | 'push' | 'merge' | 'error'
export type Day = 'christmas' | 'newYear' | 'lunarNewYear' | 'halloween'

const MAX_WORDS_LENGTH = 80
const THANKS =
  /^(?:(?:ok|yes|wow)[, ]+)?(?:thanks|thank you|thx|nice|great|perfect|fantastic|awesome|amazing|excellent|well done|love (?:it|this)|good (?:job|work|cat|girl)|i (?:love|like) |謝謝|感謝|太棒|很棒|好棒|讚)/i
const SCOLD =
  /^(?:no[,.!]|no$|nope|wrong|bad (?:cat|girl)|that(?:'s| is) (?:wrong|not)|you broke|why did you|不對|錯了|不是這樣)/i

// Reads the start of a short message on this machine, and keeps nothing of it.
export function feelingOf(text: string): Feeling | null {
  const words = text.trim()

  if (words.length > MAX_WORDS_LENGTH) {
    return null
  }

  if (SCOLD.test(words)) {
    return 'scolded'
  }

  return THANKS.test(words) ? 'thanked' : null
}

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
