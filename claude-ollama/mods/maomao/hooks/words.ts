export type Feeling = 'scolded' | 'sorry' | 'adored' | 'thanked' | 'laughed' | 'greeted' | 'leaving'

type Words = {
  // The message starts with one of these.
  opens?: readonly string[]
  // The message is one of these and nothing more, since longer ones mean something else.
  alone?: readonly string[]
}

// The first feeling that fits wins, so blame comes before praise ("nice try").
export const WORDS: Record<Feeling, Words> = {
  scolded: {
    opens: [
      'no,', 'no.', 'no!', 'nope', 'wrong', 'bad cat', 'bad girl', "that's wrong", 'that is wrong', "that's not",
      'that is not', 'you broke', 'why did you', 'nice try', 'not again', 'not what i', 'stop it', 'terrible', 'wtf',
      '不對', '錯了', '不是這樣', '不是啦', '不，', '搞錯', '你搞錯', '你弄壞', '你又', '怎麼又', '又錯', '又壞', '壞貓',
      '笨貓', '爛死', '太爛', '好爛', '傻眼', '不要亂', '別亂',
    ],
    alone: ['no', 'bad', '不', '不行', '不好', '不要', '爛', '錯'],
  },
  sorry: {
    opens: ['sorry', 'my bad', 'my mistake', 'my fault', 'i was wrong', '對不起', '抱歉', '不好意思', '我的錯', '我錯', '是我錯', '我搞錯'],
  },
  adored: {
    opens: ['cute', 'so cute', 'how cute', 'adorable', 'good cat', 'good girl', 'pretty cat', '可愛', '好可愛', '太可愛', '超可愛', '好萌', '乖貓', '好乖', '貓貓', '喵'],
    alone: ['aww', 'meow', 'maomao', '乖'],
  },
  thanked: {
    opens: [
      'thanks', 'thank you', 'thx', 'ty', 'nice', 'great', 'perfect', 'fantastic', 'awesome', 'amazing', 'excellent',
      'brilliant', 'beautiful', 'wonderful', 'impressive', 'well done', 'good job', 'good work', 'love it', 'love this',
      'i love', 'i like', 'you rock', 'it works', 'that works', 'nailed it',
      '謝謝', '謝啦', '謝了', '多謝', '感謝', '感恩', '辛苦了', '太棒', '很棒', '好棒', '超棒', '真棒', '讚', '厲害', '好厲害',
      '太厲害', '太強', '好強', '完美', '漂亮', '太好了', '做得好', '幹得好', '好耶', '不錯', '很不錯', '愛你', '愛死', '我喜歡', '好喜歡',
      '成功了',
    ],
    alone: ['yay', 'cool', 'good', '好了', '水', '強'],
  },
  laughed: {
    opens: ['haha', 'hahaha', 'lol', 'lmao', 'so funny', "that's funny", '哈哈', '笑死', '好好笑', '太好笑', 'xd'],
  },
  greeted: {
    alone: ['hi', 'hello', 'hey', 'yo', 'good morning', 'morning', 'good afternoon', "i'm back", '嗨', '哈囉', '你好', '早', '早安', '午安', '我回來了', '安安'],
  },
  leaving: {
    alone: ['bye', 'goodbye', 'good night', 'goodnight', 'see you', 'see you tomorrow', "i'm done", '掰掰', '拜拜', '再見', '晚安', '收工', '下班', '下班了', '先這樣', '明天見', '我先走了'],
  },
}

const OPENER = '(?:(?:ok|okay|yes|yeah|wow|oh|omg|haha|好|好的|嗯|對|哇|喔|哦|天啊)[\\s,.!~，。！～]+)?'
const TAIL = '(?:[啊喔哦啦呀囉唷呢]|[\\s\\p{P}\\p{S}]|maomao|claude|貓貓)*$'

const escaped = (word: string) => word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
const anyOf = (words: readonly string[]) => `(?:${words.map(escaped).join('|')})`

function patternOf({ opens = [], alone = [] }: Words): RegExp {
  // An English word must end there: "ty" is thanks, "type" is not.
  const ways = [
    ...(opens.length > 0 ? [`${anyOf(opens)}(?![a-z])`] : []),
    ...(alone.length > 0 ? [`${anyOf(alone)}${TAIL}`] : []),
  ]

  return new RegExp(`^${OPENER}(?:${ways.join('|')})`, 'iu')
}

// Built once, when she loads.
const PATTERNS = (Object.keys(WORDS) as Feeling[]).map(feeling => [feeling, patternOf(WORDS[feeling])] as const)

const MAX_LENGTH = 80

// Reads the start of a short message on this machine, and keeps nothing of it.
export function feelingOf(text: string): Feeling | null {
  const words = text.trim().replaceAll('’', "'")

  if (words.length > MAX_LENGTH) {
    return null
  }

  return PATTERNS.find(([, pattern]) => pattern.test(words))?.[0] ?? null
}
