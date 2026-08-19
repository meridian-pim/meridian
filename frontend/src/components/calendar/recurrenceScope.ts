import { reactive } from 'vue'

import type { RecurrenceScope } from '@/api/events'

export const DEFAULT_RECURRENCE_SCOPE: RecurrenceScope = 'this'

export const RECURRENCE_SCOPES: readonly RecurrenceScope[] = [
  'this',
  'this_and_future',
  'all',
] as const

interface RecurrenceScopeState {
  open: boolean
  selected: RecurrenceScope
  resolve: ((scope: RecurrenceScope | null) => void) | null
}

export const recurrenceScopeState = reactive<RecurrenceScopeState>({
  open: false,
  selected: DEFAULT_RECURRENCE_SCOPE,
  resolve: null,
})

function finish(scope: RecurrenceScope | null): void {
  const resolve = recurrenceScopeState.resolve
  recurrenceScopeState.open = false
  recurrenceScopeState.resolve = null
  recurrenceScopeState.selected = DEFAULT_RECURRENCE_SCOPE
  resolve?.(scope)
}

export function resolveRecurrenceScope(scope: RecurrenceScope | null): void {
  finish(scope)
}

/** 永远询问，不记住选择；每次打开都默认「仅此次」。 */
export function promptRecurrenceScope(): Promise<RecurrenceScope | null> {
  if (recurrenceScopeState.resolve) finish(null)
  recurrenceScopeState.selected = DEFAULT_RECURRENCE_SCOPE
  recurrenceScopeState.open = true
  return new Promise((resolve) => {
    recurrenceScopeState.resolve = resolve
  })
}

export async function promptRecurrenceScopeIfNeeded(
  isRecurring: boolean,
): Promise<RecurrenceScope | null | 'not-recurring'> {
  if (!isRecurring) return 'not-recurring'
  return promptRecurrenceScope()
}
