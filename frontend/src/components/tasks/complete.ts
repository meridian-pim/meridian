import type { InfiniteData } from '@tanstack/vue-query'

import type { Page } from '@/api/client'
import type { RecurrenceScope, TaskOccurrenceOut } from '@/api/tasks'

export interface CompleteVariables {
  id: number
  recurrenceId: string | null
  completed: boolean
  scope: RecurrenceScope
  etag: string | null
}

export type TaskInfiniteData = InfiniteData<Page<TaskOccurrenceOut>, string | undefined>

export function occurrenceRowKey(item: Pick<TaskOccurrenceOut, 'id' | 'recurrence_id'>): string {
  return `${item.id}:${item.recurrence_id ?? ''}`
}

function matchesTarget(item: TaskOccurrenceOut, variables: CompleteVariables): boolean {
  if (item.id !== variables.id) return false
  if (variables.scope === 'all') return true
  return (item.recurrence_id ?? null) === (variables.recurrenceId ?? null)
}

/** 勾选后立刻变灰：写入 COMPLETED；失败时由 useOptimisticMutation 回滚快照。 */
export function applyCompleteOptimistic(
  current: TaskInfiniteData | undefined,
  variables: CompleteVariables,
): TaskInfiniteData | undefined {
  if (!current) return current
  const nextStatus = variables.completed ? 'COMPLETED' : 'NEEDS-ACTION'
  const nextPercent = variables.completed ? 100 : 0
  return {
    ...current,
    pages: current.pages.map((page) => ({
      ...page,
      items: page.items.map((item) =>
        matchesTarget(item, variables)
          ? { ...item, status: nextStatus, percent_complete: nextPercent }
          : item,
      ),
    })),
  }
}
