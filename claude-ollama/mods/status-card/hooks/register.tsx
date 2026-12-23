import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { Activity, CardState } from '../types'
import { activityOf, CARD_SCHEMA, parseCard, promptFor, rowsSince, RULES } from './card'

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

    return next(e)
    // The card must never cost a tool call.
  }).catch(($, e, next) => next(e))

  on('command.run', { command: 'card' }, async $ => {
    if (isPaneOpen) {
      await $.ui.close({ id: PANE })
      isPaneOpen = false

      return { text: 'Status card closed.', isTextDisplayOnly: true }
    }

    await $.ui.open({ id: PANE, title: TITLE })
    isPaneOpen = true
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
