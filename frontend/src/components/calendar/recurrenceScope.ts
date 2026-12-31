import { reactive } from 'vue'

import type { RecurrenceScope } from '@/api/events'

export const DEFAULT_RECURRENCE_SCOPE: RecurrenceScope = 'this'

export const RECURRENCE_SCOPES: readonly RecurrenceScope[] = [
  'this',
  'this_and_future',
  'all',
] as const

export interface RecurrenceScopePromptOptions {
  /** 提醒改动不能只写在例外上：禁用「仅此次」，默认「此次及以后」。 */
  reminderSeriesOnly?: boolean
  projectSeriesOnly?: boolean
}

interface RecurrenceScopeState {
  open: boolean
  selected: RecurrenceScope
  projectSeriesOnly: boolean
  thisDisabled: boolean
  resolve: ((scope: RecurrenceScope | null) => void) | null
}

export const recurrenceScopeState = reactive<RecurrenceScopeState>({
  open: false,
  selected: DEFAULT_RECURRENCE_SCOPE,
  projectSeriesOnly: false,
  thisDisabled: false,
  resolve: null,
})

function finish(scope: RecurrenceScope | null): void {
  const resolve = recurrenceScopeState.resolve
  recurrenceScopeState.open = false
  recurrenceScopeState.resolve = null
  recurrenceScopeState.selected = DEFAULT_RECURRENCE_SCOPE
  recurrenceScopeState.projectSeriesOnly = false
  recurrenceScopeState.thisDisabled = false
  resolve?.(scope)
}

export function resolveRecurrenceScope(scope: RecurrenceScope | null): void {
  finish(recurrenceScopeState.projectSeriesOnly && scope !== 'all' ? null : scope)
}

/** 永远询问，不记住选择；每次打开都默认「仅此次」，修改项目只允许整个系列。 */
export function promptRecurrenceScope(
  options?: RecurrenceScopePromptOptions,
): Promise<RecurrenceScope | null> {
  if (recurrenceScopeState.resolve) finish(null)
  recurrenceScopeState.thisDisabled = Boolean(options?.reminderSeriesOnly)
  recurrenceScopeState.projectSeriesOnly = Boolean(options?.projectSeriesOnly)
  recurrenceScopeState.selected = options?.projectSeriesOnly
    ? 'all'
    : options?.reminderSeriesOnly
      ? 'this_and_future'
      : DEFAULT_RECURRENCE_SCOPE
  recurrenceScopeState.open = true
  return new Promise((resolve) => {
    recurrenceScopeState.resolve = resolve
  })
}

export async function promptRecurrenceScopeIfNeeded(
  isRecurring: boolean,
  options?: RecurrenceScopePromptOptions,
): Promise<RecurrenceScope | null | 'not-recurring'> {
  if (!isRecurring) return 'not-recurring'
  return promptRecurrenceScope(options)
}
