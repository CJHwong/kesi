export type Ending = 'caught' | 'escaped'


// The name each tool gives the task it leaves running.
export function taskStartedBy(tool: string, result: unknown): string | null {
  const { backgroundTaskId, agentId, taskId, status } = (result ?? {}) as Record<string, unknown>
  const candidates: Record<string, unknown> = {
    Bash: backgroundTaskId,
    // Another status is an agent that already answered, or a teammate that never ends.
    Agent: status === 'async_launched' ? agentId : undefined,
    Workflow: taskId,
  }
  const id = candidates[tool]

  return typeof id === 'string' && id !== '' ? id : null
}

const NOTICE = /<task-notification>([\s\S]*?)<\/task-notification>/g

function fieldOf(notice: string, name: string): string | null {
  return new RegExp(`<${name}>\\s*([^<]*?)\\s*</${name}>`).exec(notice)?.[1] ?? null
}

// One message can carry the end of several tasks.
export function endingsIn(text: string): { id: string; status: string }[] {
  return [...text.matchAll(NOTICE)].flatMap(([, notice = '']) => {
    const id = fieldOf(notice, 'task-id')
    const status = fieldOf(notice, 'status')

    return id === null || status === null ? [] : [{ id, status }]
  })
}

// A stopped task is neither: somebody chose it, so it is no news.
export function endingOf(statuses: string[]): Ending | null {
  if (statuses.includes('failed')) {
    return 'escaped'
  }

  return statuses.includes('completed') ? 'caught' : null
}
