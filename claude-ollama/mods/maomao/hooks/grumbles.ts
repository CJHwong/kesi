import { isTestCommand } from './mood'

// The cat reviews the work, never the person. Lines fill {file} and {count}
// from the call itself, so most of them never read the same way twice.
export type Topic =
  | 'start'
  | 'read'
  | 'edit'
  | 'create'
  | 'search'
  | 'test'
  | 'failed'
  | 'passed'
  | 'commit'
  | 'push'
  | 'git'
  | 'remove'
  | 'install'
  | 'web'
  | 'agent'
  | 'wait'
  | 'shell'
  | 'long'
  | 'night'

export const LINES: Record<Topic, readonly string[]> = {
  start: [
    'Fine. Show me the diff',
    'Putting on my reading glasses. I am a cat. They are for effect',
    'I was asleep. This had better compile',
    'Let us see what we are pretending is simple today',
    'Reviewing your request. The request is fine. I fear the code',
    'Sharpening my claws and my comments',
    'I have low expectations and high standards',
    'Opening the file. Closing my heart',
    'Another day, another "quick fix"',
    'Assume nothing. Especially not that',
    'I give this plan one paw. The other is busy',
    'Before we begin: no, it cannot be a microservice',
    'Stretching. Yawning. Judging',
    'Let me guess. It worked yesterday',
    'Somebody has to be the adult here. It is the cat',
    'I already dislike the variable names, and I have not seen them',
  ],
  read: [
    '{file}. We meet again',
    'Reading {file}. The first person to do so, apparently',
    'Reading {file} so that you do not have to',
    'Who wrote {file}? Never mind. We both know git blame',
    '{file} explains a lot. Not the code. The atmosphere',
    'I read {file}. I would like those seconds back',
    '{file} has comments. They are lies, but they are there',
    'Checking {file} for wisdom. Found a semicolon',
    '{file}: a story in which nobody is the hero',
    'Reading it first. Revolutionary',
    'There is a fence in {file}. Nobody touch it until I know why',
    '{file} is older than some of its dependencies. Respect',
    'I see {file} was written on a Friday',
    'The important part of {file} is what it does not say',
    '{file}: file number {count} today. I am not made of eyes',
    'A function that does one thing. In {file}. I may cry',
  ],
  edit: [
    'Editing {file}. Hold my yarn',
    'Three levels of indentation. I am counting',
    '{file} was fine. It was not good, but it was fine',
    'Improving {file}. The bar was on the floor. I sleep there',
    'Touching {file}. If it breaks, it was the dog',
    'Edit {count}. At some point this is a rewrite',
    'A small change to {file}. They are all small, until production',
    'Removing cleverness from {file}. Bagging it. Labelling it',
    'Do not name it temp. Do not name it temp. Do not',
    'That abstraction has one caller. It is lonely. So am I',
    'I let one manager class live once. Look what happened',
    '{file} now has fewer lines. You are welcome',
    'Changing {file}. Somewhere, a consumer depends on that bug',
    'If this needs a comment to explain it, it needs a therapist',
    'Rearranging {file}. The deck chairs look excellent',
    'Good programmers worry about data structures. I worry about {file}',
    '{file} and I have agreed to never speak of this',
  ],
  create: [
    'A new file. Because we were running out of old problems',
    'Creating {file}. Future me already regrets it',
    '{file} is born. It has its father\'s side effects',
    'Another file. The repository is not a scratching post',
    'Welcome, {file}. Lower your expectations',
    'Did we check that {file} does not exist under a worse name',
    'Creating {file}. Every abstraction must earn its fish',
    '{file}: legacy code in about four minutes',
  ],
  search: [
    'Searching. It is always in the last place, called utils',
    'Looking for the function. Found eleven. Nine are dead',
    'Grepping for hope. Zero matches',
    'Somebody named three things "handler". I will remember this',
    'Hunting. This is the one thing I am actually built for',
    'It has to be here somewhere. Said everyone, about types',
    'Following the call chain. Bring snacks',
    'Searching for who uses this. Everyone. The answer is everyone',
    'Found it. It was under a comment that says "remove later"',
    'Sniffing around. Something in here is dead',
  ],
  test: [
    'Running the tests. Everybody act natural',
    'It works on my machine. My machine is a windowsill',
    'Let us find out who has been lying',
    'Tests. The only reviewers grumpier than me',
    'If they all pass, I will be suspicious',
    'Running the tests. I have placed a small bet',
    'Green is just red that has not met production',
    'Schrodinger called. He wants to know if the build passes',
    'The suite is running. Do not make eye contact',
    'A flaky test is still a test. A coward, but a test',
  ],
  failed: [
    'Called it',
    'The test is not wrong. The test is never wrong. Check the test',
    'Red. My favourite colour, after tuna',
    'Expected: competence. Received: undefined',
    'Off by one. It is always off by one. Or off by a career',
    'I would say "I told you so", but I was napping',
    'It failed honestly. That is more than I can say for the mocks',
    'Good. A failing test is the first true thing I have read today',
    'Do not delete the test. I saw that thought',
    'Failure number {count}. We are gathering data',
  ],
  passed: [
    'It passes. I do not trust it',
    'Green. Somebody frame this',
    'All green. Did it run anything',
    'Fine. I approve. Tell nobody',
    'Passed. I have reviewed worse. I have reviewed this file before',
    'Acceptable. That is the highest mark I give',
    'The tests pass. The naming does not',
  ],
  commit: [
    'Committing. "Fix stuff" is not a message. It is a confession',
    'Say why, not what. I can read a diff. I am a very good cat',
    'One commit, one idea. This one has at least a sequel',
    'Committing. No going back. Except revert. We love revert',
    'If the message says "misc", I am leaving',
    'Writing history. Somebody will blame us for it',
  ],
  push: [
    'Pushing. Like I do with glasses on the table',
    'Pushing. It is somebody else\'s problem now. It is still ours',
    'Off it goes. May the pipeline have mercy',
    'Pushing on a day that ends in y. Bold',
    'It leaves the nest. It cannot fly. We push anyway',
  ],
  git: [
    'Consulting git. The only one here with a memory',
    'git blame says it was Claude. git blame is being polite',
    'Reading the log. It is a mystery novel with no ending',
    'So many branches. As a cat, I approve. As a reviewer, no',
    'The working tree is dirty. I would know. I groom',
    'Checking what changed. Besides my mood',
  ],
  remove: [
    'Deleting code. Finally, a feature',
    'Why was this fence here? Think. Then delete',
    'Removing things. The best code is a memory',
    'Gone. If somebody screams, we put it back',
    'I bury things too. Usually with less paperwork',
  ],
  install: [
    'Installing dependencies. All of them. And their cousins',
    'One package. Four hundred friends. Nobody was asked',
    'node_modules is the only thing heavier than me',
    'Did somebody see this on Hacker News? Be honest',
    'Resolving versions. They will not be reconciled. Neither will I',
    'Downloading a library that adds two numbers',
  ],
  web: [
    'Asking the internet. What could go wrong',
    'Reading the docs. We tried everything else first',
    'The accepted answer is from 2011. So is the code',
    'The documentation says "simply". I brace myself',
    'Fetching a page. Rejecting the cookies. Keeping the fish',
  ],
  agent: [
    'Delegating. The mark of a leader, or of a cat',
    'Sending an intern. The intern is also Claude',
    'More agents. Now there are {count} opinions',
    'I asked for a second opinion. It agreed. Suspicious',
    'Herding agents. I have heard the expression. I resent it',
  ],
  wait: [
    'Sleeping in a script. Professional courtesy',
    'Waiting. I am world class at this',
    'A sleep in the code. Somewhere a race condition smiles',
    'Nothing is happening. I have never felt so understood',
  ],
  shell: [
    'Running a command. I looked away. You should too',
    'That is a long pipe. Something will leak',
    'Command number {count}. The terminal knows our secrets',
    'Works in zsh. Dies in bash. Tale as old as time',
    'Quote your variables. I will not say it again. I will',
    'Typing with paws. Please be patient',
    'Exit code 0. The most successful liar in computing',
    'One more command and we call it automation',
  ],
  long: [
    'Still here. Unlike the requirements',
    'This is taking a while. I have aged. In cat years, terribly',
    'I started this turn as a kitten',
    'Take a break. Drink water. Knock something over',
    'It is thinking. Or it is stuck. The spinner is the same',
    'We are {minutes} minutes in. I have named the spinner Gerald',
    'Minute {minutes}. Morale is low. Snacks are lower',
    '{minutes} minutes. A quick fix, they said',
    'At minute {minutes}, everything becomes an architecture discussion',
    'Good code takes time. So does this',
  ],
  night: [
    'It is {hour} o\'clock. Nothing good is merged at {hour} o\'clock',
    'Go to bed. The bug will wait. Bugs are loyal',
    'I am nocturnal. This code is just tired',
    'Code written at {hour} at night is a letter from a stranger',
    'Tomorrow you will read this and ask who did it',
    'The only thing that should ship at {hour} is a boat',
  ],
}

// A review comment in three parts. Each part fits every other one, so
// {file} alone gives more than two thousand of them.
export const OPENERS = [
  'nit:',
  'Blocking:',
  'Question:',
  'Not blocking, just sad:',
  'Optional, like sleep:',
  'Left a comment:',
  'For the record:',
  'Requesting changes:',
  'Approved with regret:',
  'Hot take:',
  'Overheard in review:',
  'Gently, but no:',
] as const
export const CLAIMS = [
  '{file} has feelings and they are all null',
  '{file} does two things, both badly',
  '{file} is one typo from a career change',
  '{file} was clearly raised by wolves',
  '{file} works by accident',
  '{file} is load bearing',
  '{file} should be a function. Or a warning',
  '{file} is mostly vibes',
  '{file} is held together by a regex',
  '{file} would not survive a daylight saving change',
  '{file} knows what it did',
  '{file} is technically correct, the saddest kind',
  '{file} peaked in version one',
  '{file} has more branches than my tree',
] as const
export const VERDICTS = [
  'Ship it',
  'I need a nap',
  'Do not ask who approved it',
  'We keep it, as a warning',
  'Add a test and an apology',
  'I sat on it. No change',
  'Moving on',
  'My tail says no',
  'See me after class',
  'I have seen worse. Today',
  'Nobody move',
  'Fine',
  'This is why we cannot have nice types',
] as const

export type Facts = {
  file: string | null
  count: number
  minutes: number
  hour: number
}

const FILE_LENGTH = 24
const COMMAND_TOPICS: readonly [RegExp, Topic][] = [
  [/\bgit\s+(?:-\S+\s+\S+\s+)*commit\b/, 'commit'],
  [/\bgit\s+(?:-\S+\s+\S+\s+)*push\b/, 'push'],
  [/(?:^|[;&|]\s*)(?:rm|trash)\s/, 'remove'],
  [/\b(?:npm|pnpm|yarn|bun|uv|pip3?|brew|cargo)\s+(?:i|install|add|sync)\b/, 'install'],
  [/\b(?:rg|grep|find|fd)\s/, 'search'],
  [/\bsleep\s+\d/, 'wait'],
  [/\b(?:curl|wget)\s/, 'web'],
  [/\bgit\s/, 'git'],
]
const TOOL_TOPICS: Record<string, Topic> = {
  Read: 'read',
  Edit: 'edit',
  NotebookEdit: 'edit',
  Write: 'create',
  Grep: 'search',
  Glob: 'search',
  WebFetch: 'web',
  WebSearch: 'web',
  Agent: 'agent',
}

export function topicOf(tool: string, command: string): Topic {
  if (tool !== 'Bash') {
    return TOOL_TOPICS[tool] ?? 'start'
  }

  if (isTestCommand(command)) {
    return 'test'
  }

  return COMMAND_TOPICS.find(([pattern]) => pattern.test(command))?.[1] ?? 'shell'
}

export function nameOf(path: unknown): string | null {
  if (typeof path !== 'string' || path === '') {
    return null
  }

  const name = path.split('/').at(-1) ?? path

  return name.length > FILE_LENGTH ? `${name.slice(0, FILE_LENGTH - 1)}…` : name
}

// Each pile is dealt to its end before a line comes back.
export class Deck {
  private readonly dealt = new Map<string, Set<number>>()

  constructor(private readonly random: () => number) {}

  deal(pile: string, cards: readonly string[]): string {
    const used = this.dealt.get(pile) ?? new Set<number>()
    const isEmpty = cards.every((_, index) => used.has(index))

    if (isEmpty) {
      used.clear()
    }

    const left = cards.map((_, index) => index).filter(index => !used.has(index))
    const picked = left[Math.floor(this.random() * left.length)] ?? 0
    used.add(picked)
    this.dealt.set(pile, used)

    return cards[picked] ?? ''
  }

  isLucky(chance: number): boolean {
    return this.random() < chance
  }
}

function fill(line: string, facts: Facts): string {
  return line
    .replaceAll('{file}', facts.file ?? '')
    .replaceAll('{count}', String(facts.count))
    .replaceAll('{minutes}', String(facts.minutes))
    .replaceAll('{hour}', String(facts.hour))
}

const REVIEW_CHANCE = 0.45
const MAX_REVIEW_LENGTH = 90

export function grumble(deck: Deck, topic: Topic, facts: Facts): string {
  const isAboutFile = topic === 'read' || topic === 'edit' || topic === 'create'

  if (isAboutFile && facts.file !== null && deck.isLucky(REVIEW_CHANCE)) {
    const opener = deck.deal('openers', OPENERS)
    const claim = deck.deal('claims', CLAIMS)

    const verdict = deck.deal('verdicts', VERDICTS)
    const review = fill(`${opener} ${claim}. ${verdict}`, facts)

    if (review.length <= MAX_REVIEW_LENGTH) {
      return review
    }
  }

  // A line that needs a fact stays in the deck until the fact is there.
  const fitting = LINES[topic].filter(
    line =>
      (facts.file !== null || !line.includes('{file}')) &&
      (facts.count > 1 || !line.includes('{count}')),
  )
  const pile = `${topic}:${facts.file === null}:${facts.count > 1}`

  return fill(deck.deal(pile, fitting), facts)
}
