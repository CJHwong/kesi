import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { QuickMessage, QuickStyle } from '../types'
import {
  add,
  applyCommand,
  countRepeat,
  ENTER_MARK,
  fitCells,
  isWorthSaving,
  labelOf,
  parseSlashCommand,
  STARTER_MESSAGES,
} from './messages'

const STORE_KEY = 'messages'
const messagesAtom = atom(
  { plugin: 'quick-messages', key: 'messages' } as const,
  [],
  { shape: 'messages-1' },
)

const STYLE_KEY = 'style'
const styleAtom = atom(
  { plugin: 'quick-messages', key: 'style' } as const,
  'compact',
)
const offerAtom = atom(
  { plugin: 'quick-messages', key: 'offer' } as const,
  null,
)
const MAX_OFFER_CELLS = 24
// Two columns of the longest label, plus the border.
const BOX_WIDTH = 76
const COLUMN_WIDTH = 36

async function changeStyle($: EngineInterface, name: string): Promise<string> {
  if (name !== 'compact' && name !== 'boxed') {
    return `The style is compact or boxed, not "${name}".`
  }

  await $.store.set(STYLE_KEY, name)
  await update($, styleAtom, () => name)

  return `Style set to ${name}.`
}

async function loadMessages($: EngineInterface): Promise<QuickMessage[]> {
  const stored = await $.store.get(STORE_KEY)

  return stored === undefined ? STARTER_MESSAGES : (stored as QuickMessage[])
}

// What is on the row, from the store that all sessions share.
async function refreshRow($: EngineInterface): Promise<void> {
  const messages = await loadMessages($)
  const style = await $.store.get(STYLE_KEY)
  await update($, messagesAtom, () => messages)
  await update($, styleAtom, (): QuickStyle =>
    style === 'boxed' ? 'boxed' : 'compact',
  )
}

async function saveOffer($: EngineInterface, text: string): Promise<void> {
  const { messages, reply } = add(await loadMessages($), text)
  await $.store.set(STORE_KEY, messages)
  await update($, messagesAtom, () => messages)
  await update($, offerAtom, () => null)
  $.ui.toast(reply.split('\n')[0] ?? reply)
}

async function fillPrompt($: EngineInterface, text: string): Promise<void> {
  // Insert, not replace: a click must not erase a draft.
  const filled = await $.prompt.fill({ text, mode: 'insert' })

  if (!filled.isFilled) {
    $.ui.toast('Quick message: the input box did not take the text')
  }
}

async function sendPrompt($: EngineInterface, text: string): Promise<void> {
  const sent = await $.prompt.submit({ text, asUser: true })

  if (sent.drop !== undefined) {
    $.ui.toast(`Quick message not sent: ${sent.drop}`)
  }
}

async function runCommand(
  $: EngineInterface,
  command: string,
  args: string,
): Promise<void> {
  await $.command.run({ command, args })
}

function deliver($: EngineInterface, message: QuickMessage): Promise<void> {
  if (message.needsEnter) {
    return fillPrompt($, message.text)
  }

  // Submitted text is only words to Claude; a command has its own call.
  const slashCommand = parseSlashCommand(message.text)

  return slashCommand === null
    ? sendPrompt($, message.text)
    : runCommand($, slashCommand.command, slashCommand.args)
}

function useMessage($: EngineInterface, message: QuickMessage): void {
  // Not awaited: a send waits for idle, longer than a press handler may run.
  void deliver($, message).catch((error: unknown) => {
    $.ui.toast(`Quick message failed: ${String(error)}`)
  })
}

export const register: Register = on => {
  // In memory only: what you type is never written to disk by this count.
  const timesSent = new Map<string, number>()

  on('session.start', async ($, e, next) => {
    await $.command.register({
      name: 'quick',
      description: 'Change the quick messages above the prompt',
      argumentHint:
        '[add [--fill] <message> | edit <number> <text> | move <from> <to> | name <number> <name> | remove <number> | style compact|boxed | list]',
      immediate: true,
    })
    await refreshRow($)

    return next(e)
  })

  // The row comes back when a turn ends: show what other sessions changed.
  on('turn.complete', async ($, e, next) => {
    if (e.agentId === undefined) {
      await refreshRow($)
    }

    return next(e)
  })

  on('prompt.submit', async ($, e, next) => {
    const isTyped = e.origin.kind === 'composer' && e.command === undefined
    const text = e.text.trim()

    if (!isTyped || text === '') {
      return next(e)
    }

    const count = countRepeat(timesSent, text)
    const messages = await read($, messagesAtom)
    const offer = isWorthSaving(messages, text, count) ? text : null
    await update($, offerAtom, () => offer)

    return next(e)
  }).catch(($, e, next) => {
    // Counting is a convenience: its failure must not hold back a prompt.
    $.ui.toast(`Quick message count failed: ${next.error.message}`)

    return next(e)
  })

  on('command.run', { command: 'quick' }, async ($, e) => {
    const [action, styleName = ''] = e.args.trim().split(/\s+/)

    if (action === 'style') {
      const reply = await changeStyle($, styleName)

      return { text: reply, isTextDisplayOnly: true }
    }

    // The store, not this session's copy: another session may have changed it.
    const current = await loadMessages($)
    const change = applyCommand(current, e.args)

    if (change.messages !== current) {
      await $.store.set(STORE_KEY, change.messages)
    }

    await update($, messagesAtom, () => change.messages)

    return { text: change.reply, isTextDisplayOnly: true }
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const messages = await read($, messagesAtom)
    const offer = await read($, offerAtom)
    // A survey uses the digit keys. An agent's view is not where a send goes.
    // While Claude works there is nothing to answer, so the row stays away.
    const isHidden =
      e.props.isWorking ||
      e.props.hasSurvey ||
      e.props.view.agentId !== undefined ||
      (messages.length === 0 && offer === null)

    if (isHidden) {
      return next(e)
    }

    const { Box, Button, Text } = $.ui.resolve(e)
    const style = await read($, styleAtom)
    // The engine draws the key in the accent color; the mark is dim beside it.
    const buttons = messages.map((message, index) => (
      <Button
        key={`message-${index + 1}`}
        hotkey={String(index + 1)}
        plain
        onPress={() => useMessage($, message)}
      >
        {labelOf(message, style)}
        {message.needsEnter && <Text dimColor>{ENTER_MARK}</Text>}
      </Button>
    ))

    // Click it, or press + while the row has the keyboard (ctrl+x tab).
    const offerButton = offer !== null && (
      <Box flexDirection="row" paddingX={1}>
        <Button
          key="save-offer"
          hotkey="+"
          plain
          dimColor
          label={`save "${fitCells(offer, MAX_OFFER_CELLS)}"`}
          onPress={() => saveOffer($, offer)}
        />
      </Box>
    )

    if (style === 'boxed') {
      // Down the left column, then the right. Where only one column fits, the
      // right one wraps below the left and the keys still run in order.
      const rows = Math.ceil(buttons.length / 2)
      const columns = [buttons.slice(0, rows), buttons.slice(rows)].filter(
        column => column.length > 0,
      )

      return (
        <Box
          flexDirection="row"
          flexWrap="wrap"
          width={Math.min(BOX_WIDTH, e.props.bodyColumns)}
          borderStyle="round"
          borderDimColor
          paddingX={1}
          marginTop={1}
        >
          {columns.map((column, index) => (
            <Box
              key={`column-${index + 1}`}
              flexDirection="column"
              width={COLUMN_WIDTH}
              paddingX={1}
            >
              {column}
            </Box>
          ))}
          {offerButton}
        </Box>
      )
    }

    return (
      <Box flexDirection="row" flexWrap="wrap" columnGap={1} marginTop={1}>
        {buttons.map(button => (
          // The background of your own past prompts: visible, but no new colour.
          <Box
            flexDirection="row"
            paddingX={1}
            backgroundColor="userMessageBackground"
          >
            {button}
          </Box>
        ))}
        {offerButton}
      </Box>
    )
  })
}
