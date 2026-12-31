import { reactive } from 'vue'

import type { RecurrenceScope } from '@/api/tasks'

export interface RecurrenceScopePrompt {
  open: boolean
  projectSeriesOnly: boolean
  hasRecurrenceId: boolean
  resolve: ((scope: RecurrenceScope | null) => void) | null
}

export const recurrenceScopeState = reactive<RecurrenceScopePrompt>({
  open: false,
  projectSeriesOnly: false,
  hasRecurrenceId: true,
  resolve: null,
})

function finish(scope: RecurrenceScope | null): void {
  const resolve = recurrenceScopeState.resolve
  recurrenceScopeState.open = false
  recurrenceScopeState.resolve = null
  resolve?.(scope)
}

export function resolveRecurrenceScope(scope: RecurrenceScope | null): void {
  finish(recurrenceScopeState.projectSeriesOnly && scope !== 'all' ? null : scope)
}

/** 重复待办每次都问范围，默认「仅此次」。不记住选择。 */
export function askRecurrenceScope(
  hasRecurrenceId = true,
  projectSeriesOnly = false,
): Promise<RecurrenceScope | null> {
  if (recurrenceScopeState.resolve) finish(null)
  recurrenceScopeState.projectSeriesOnly = projectSeriesOnly
  recurrenceScopeState.hasRecurrenceId = hasRecurrenceId && !projectSeriesOnly
  recurrenceScopeState.open = true
  return new Promise((resolve) => {
    recurrenceScopeState.resolve = resolve
  })
}

export function useRecurrenceScope() {
  return { askRecurrenceScope }
}
