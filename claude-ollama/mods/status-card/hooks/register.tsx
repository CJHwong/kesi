import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { Activity, CardState, Deed, Ledger, Made } from '../types'
import { activityOf, CARD_SCHEMA, parseCard, promptFor, rowsSince, RULES } from './card'
import { actsIn, madeIn, merge, shortPath, wasRefused, without } from './ledger'
import type { Place } from './ledger'

const PANE = 'status-card'
const TITLE = 'Status'
const MODEL = 'haiku'
const EMPTY: CardState = {
  card: null,
  coveredUntil: null,
  updatedAt: null,
  isUpdating: false,
  problem: null,
  tokens: 0,
}
const stateAtom = atom({ plugin: 'status-card', key: 'state' } as const, EMPTY, {
  shape: 'state-2',
})
const activityAtom = atom(
  { plugin: 'status-card', key: 'activity' } as const,
  null,
  { shape: 'activity-1' },
)

const NOTHING: Ledger = { deeds: [], made: [], isLong: false }
const ledgerAtom = atom({ plugin: 'status-card', key: 'ledger' } as const, NOTHING, {
  shape: 'ledger-2',
})
const earlierAtom = atom({ plugin: 'status-card', key: 'earlier' } as const, [] as Made[], {
  shape: 'earlier-1',
})
const MAX_KEPT = 100
// Another session writes in milliseconds, so a few tries are plenty.
const SAVE_TRIES = 5
// Enough for a long day, and a bound for the memory.
const MAX_DEEDS = 200
const SHORT_LIST = 5

async function placeOf($: EngineInterface): Promise<Place> {
  return { cwd: await $.session.cwd(), home: (await $.env.get('HOME')) ?? '' }
}

// Sessions of one project share a list. It holds paths, so it stays on this machine.
async function listKey($: EngineInterface): Promise<string> {
  return `left behind in ${await $.session.root()}`
}

// Another session can write between the read and the write: then read again.
async function changeKept($: EngineInterface, change: (kept: Made[]) => Made[]): Promise<void> {
  const key = await listKey($)

  for (let tries = 0; tries < SAVE_TRIES; tries += 1) {
    const { value, version } = await $.store.get(key, { isVersioned: true })
    const kept = change((value as Made[] | undefined) ?? []).slice(-MAX_KEPT)
    const { isSet } = await $.store.set(key, kept, { ifVersion: version })

    if (isSet) {
      return
    }
  }

  throw new Error(`the list of what is left behind stayed busy for ${SAVE_TRIES} tries`)
}

async function loadEarlier($: EngineInterface): Promise<void> {
  const kept = ((await $.store.get(await listKey($))) as Made[] | undefined) ?? []
  const { made } = await read($, ledgerAtom)
  await update($, earlierAtom, () => without(kept, made))
}

async function forgetEarlier($: EngineInterface): Promise<void> {
  const earlier = await read($, earlierAtom)
  await changeKept($, kept => without(kept, earlier))
  await update($, earlierAtom, () => [])
}

type Call = { tool: string; input: Record<string, unknown>; byAgent: boolean }
type Before = { place: Place; fresh: Made[] }

let rmAlias: Promise<boolean> | null = null

// Asked once, at the first rm. Without an answer, rm counts as a real deletion.
async function askForRmAlias($: EngineInterface): Promise<boolean> {
  const shell = (await $.env.get('SHELL')) ?? '/bin/sh'
  const { stdout } = await $.process.run([shell, '-ic', 'alias rm'], { timeoutMs: 3000 })

  return /^(?:alias )?rm[ =]['"]?\S*trash/m.test(stdout)
}

// Before the call runs: what is already there was not made by it.
async function lookBefore($: EngineInterface, { tool, input }: Call): Promise<Before> {
  const place = await placeOf($)
  const candidates = madeIn(tool, input, place)
  const checks = await Promise.all(
    candidates.map(one => one.kind !== 'branch' && $.fs.exists(one.name).catch(() => false)),
  )

  return { place, fresh: candidates.filter((_, index) => checks[index] === false) }
}

// From the command itself, so it is free, and no model can word it differently.
async function record(
  $: EngineInterface,
  { tool, input, byAgent }: Call,
  before: Before,
  isUnsure: boolean,
): Promise<void> {
  const { fresh } = before
  const { made } = await read($, ledgerAtom)

  if (/\brm\b/.test(String(input.command))) {
    rmAlias ??= askForRmAlias($).catch(() => false)
  }

  const place = { ...before.place, isRmTrash: (await rmAlias) ?? false }
  const acts = actsIn(tool, input, place, made)

  if (acts.length === 0 && fresh.length === 0) {
    return
  }

  const at = await $.clock.now()
  const deeds = acts.map((act): Deed => ({ ...act, at, byAgent, isUnsure }))
  await update($, ledgerAtom, ledger => ({
    ...ledger,
    deeds: [...ledger.deeds, ...deeds].slice(-MAX_DEEDS),
    made: merge(ledger.made, fresh),
  }))

  // At once, not when the session ends: a crash must not lose it.
  if (fresh.length > 0) {
    await changeKept($, kept => merge(kept, fresh))
  }
}

async function isThere($: EngineInterface, { kind, name, repo }: Made): Promise<boolean> {
  if (kind !== 'branch') {
    return $.fs.exists(name)
  }

  const argv = ['git', '-C', repo ?? '.', 'show-ref', '--verify', '--quiet', `refs/heads/${name}`]

  return (await $.process.run(argv, { timeoutMs: 5000 })).exitCode === 0
}

// What is gone leaves the list. What cannot be checked stays on it.
async function checkMade($: EngineInterface): Promise<void> {
  const { made } = await read($, ledgerAtom)
  const all = [...made, ...(await read($, earlierAtom))]
  const checks = await Promise.all(all.map(one => isThere($, one).catch(() => true)))
  const gone = all.filter((_, index) => checks[index] === false)

  if (gone.length === 0) {
    return
  }

  await update($, ledgerAtom, ledger => ({ ...ledger, made: without(ledger.made, gone) }))
  await update($, earlierAtom, earlier => without(earlier, gone))
  await changeKept($, kept => without(kept, gone))
}

async function showLeftovers($: EngineInterface): Promise<void> {
  await loadEarlier($)
  await checkMade($)
}

async function writeCard($: EngineInterface): Promise<void> {
  const { card, coveredUntil } = await read($, stateAtom)
  const rows = await $.session.messages()
  const newRows = rowsSince(rows, coveredUntil)

  if (newRows.length === 0) {
    return
  }

  const reply = await $.model.complete({
    model: MODEL,
    system: RULES,
    prompt: promptFor(card, newRows),
    schema: CARD_SCHEMA,
    effort: 'low',
    maxTokens: 1500,
    timeoutMs: 45_000,
  })
  const { input_tokens: tokensRead, output_tokens: tokensWritten } = reply.usage
  await update($, stateAtom, state => ({
    ...state,
    tokens: state.tokens + tokensRead + tokensWritten,
  }))
  const written = reply.isAnswered ? parseCard(reply.text) : null

  if (written === null) {
    const problem = reply.isAnswered ? 'the reply was unreadable' : reply.reason
    await update($, stateAtom, state => ({ ...state, problem }))

    return
  }

  const updatedAt = await $.clock.now()
  await update($, stateAtom, state => ({
    ...state,
    card: written,
    coveredUntil: rows.at(-1)?.uuid ?? null,
    updatedAt,
    problem: null,
  }))
}

let isPaneOpen = false
let running: Promise<void> | null = null

async function runUpdate($: EngineInterface): Promise<void> {
  await update($, stateAtom, state => ({ ...state, isUpdating: true }))

  try {
    await writeCard($)
  } catch (error) {
    const problem = String(error)
    await update($, stateAtom, state => ({ ...state, problem }))
  } finally {
    await update($, stateAtom, state => ({ ...state, isUpdating: false }))
  }
}

// One at a time: a second update would summarise the same messages again.
function refresh($: EngineInterface): Promise<void> {
  running ??= runUpdate($).finally(() => {
    running = null
  })

  return running
}

function timeOf(milliseconds: number): string {
  return new Date(milliseconds).toTimeString().slice(0, 5)
}

function notesOf({ byAgent, isUnsure }: Deed): string {
  return [byAgent && ' (by an agent)', isUnsure && ' (not sure it worked)'].filter(Boolean).join('')
}

function nameOf({ kind, name, repo }: Made, home: string): string {
  return repo === undefined ? `${kind} ${shortPath(name, home)}` : `${kind} ${name} in ${repo.split('/').at(-1)}`
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    await $.command.register({
      name: 'card',
      description: 'Open or close the status card',
      immediate: true,
    })
    // A reload can stop an update halfway; its flag must not stay.
    await update($, stateAtom, state => ({ ...state, isUpdating: false }))

    return next(e)
  })

  // Free: the line comes from the call itself, no model reads it.
  on('tool.call', async ($, e, next) => {
    if (isPaneOpen && e.agentId === undefined) {
      const activity: Activity = {
        label: activityOf({ ...e }),
        startedAt: await $.clock.now(),
      }
      await update($, activityAtom, () => activity)
    }

    const call = { tool: e.tool, input: { ...e }, byAgent: e.agentId !== undefined }
    const before = await lookBefore($, call)
    const ran = await next(e)

    if (!wasRefused(ran)) {
      await record($, call, before, ran.isError === true)
    }

    return ran
    // The card must never cost a tool call. After one ran, next returns its result.
  }).catch(($, e, next) => next(e))

  on('command.run', { command: 'card' }, async $ => {
    if (isPaneOpen) {
      await $.ui.close({ id: PANE })
      isPaneOpen = false

      return { text: 'Status card closed.', isTextDisplayOnly: true }
    }

    await $.ui.open({ id: PANE, title: TITLE })
    isPaneOpen = true
    await showLeftovers($)
    void refresh($)

    return { text: 'Status card opened.', isTextDisplayOnly: true }
  })

  on('ui.close', { id: PANE }, ($, e, next) => {
    isPaneOpen = false

    return next(e)
  })

  // The card itself waits for the person: only opening it or refresh runs Haiku.
  on('turn.complete', async ($, e, next) => {
    if (e.agentId === undefined) {
      await update($, activityAtom, () => null)
      await checkMade($)
    }

    return next(e)
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Button, Text } = $.ui.resolve(e)
    const { card, updatedAt, isUpdating, problem, tokens } = await read(
      $,
      stateAtom,
    )
    const activity = await read($, activityAtom)
    const { deeds, made, isLong } = await read($, ledgerAtom)
    const earlier = await read($, earlierAtom)
    const shownDeeds = deeds.slice(isLong ? 0 : -SHORT_LIST).reverse()
    const { home } = await placeOf($)
    // The pane is drawn, so it is open: a reload forgets the flag, not the pane.
    isPaneOpen = true
    const age = updatedAt === null ? 'not written yet' : `at ${timeOf(updatedAt)}`
    const section = (
      title: string,
      mark: string,
      items: string[],
      color?: 'warning' | 'success',
    ) =>
      items.length > 0 && (
        <Box flexDirection="column" marginTop={1}>
          <Text bold color={color}>
            {title}
          </Text>
          {items.map(item => (
            <Box flexDirection="row">
              <Box width={2} flexShrink={0}>
                <Text color={color}>{mark}</Text>
              </Box>
              <Box flexShrink={1}>
                <Text>{item}</Text>
              </Box>
            </Box>
          ))}
        </Box>
      )

    return (
      <Box flexDirection="column" paddingX={1}>
        {card === null && !isUpdating && (
          <Text dimColor>Nothing to show yet. Refresh after a turn.</Text>
        )}
        {card !== null && <Text bold>{card.goal}</Text>}
        {activity !== null && (
          <Box marginTop={1}>
            <Text color="suggestion">
              Now: {activity.label} (since {timeOf(activity.startedAt)})
            </Text>
          </Box>
        )}
        {card !== null && section('Needs you', '?', card.needsYou, 'warning')}
        {card !== null && section('Open', '○', card.open)}
        {card !== null && section('Done', '✓', card.done, 'success')}
        {problem !== null && (
          <Box marginTop={1}>
            <Text color="error">Last update failed: {problem}</Text>
          </Box>
        )}
        {shownDeeds.length > 0 && (
          <Box flexDirection="column" marginTop={1}>
            <Text bold>Sent and deleted</Text>
            {shownDeeds.map(deed => (
              <Box flexDirection="row">
                <Box width={7} flexShrink={0}>
                  <Text dimColor>{timeOf(deed.at)}</Text>
                </Box>
                <Box width={10} flexShrink={0}>
                  <Text color={deed.mark === 'Deleted' ? 'error' : undefined}>{deed.mark}</Text>
                </Box>
                <Box flexDirection="column" flexShrink={1}>
                  <Text>
                    {deed.what}
                    <Text dimColor>{notesOf(deed)}</Text>
                  </Text>
                  {deed.names.length > 0 && (
                    <Text dimColor wrap={isLong ? 'wrap' : 'truncate-end'}>
                      {deed.names.join(', ')}
                    </Text>
                  )}
                </Box>
              </Box>
            ))}
            {(deeds.length > SHORT_LIST || deeds.some(({ names }) => names.length > 0)) && (
              <Button
                key="all-deeds"
                hotkey="a"
                plain
                dimColor
                label={isLong ? 'short list' : `show all ${deeds.length}, with every name`}
                onPress={() => update($, ledgerAtom, ledger => ({ ...ledger, isLong: !ledger.isLong }))}
              />
            )}
          </Box>
        )}
        {section('Left behind', '-', made.map(one => nameOf(one, home)))}
        {section('Left behind earlier', '-', earlier.map(one => nameOf(one, home)))}
        {earlier.length > 0 && (
          <Button
            key="forget"
            hotkey="f"
            plain
            dimColor
            label="forget these"
            onPress={() => forgetEarlier($)}
          />
        )}
        <Box flexDirection="row" gap={1} marginTop={1}>
          <Text dimColor>
            {isUpdating ? 'Haiku is writing…' : `Haiku ${age}, ${(tokens / 1000).toFixed(1)}k tokens`}
          </Text>
          {!isUpdating && (
            <Button
              key="refresh"
              hotkey="r"
              plain
              dimColor
              label="refresh"
              onPress={() => {
                void refresh($)
              }}
            />
          )}
        </Box>
      </Box>
    )
  })
}
