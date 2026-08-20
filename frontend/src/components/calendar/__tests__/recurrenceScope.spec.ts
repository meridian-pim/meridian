import { describe, expect, it } from 'vitest'

import {
  DEFAULT_RECURRENCE_SCOPE,
  promptRecurrenceScope,
  recurrenceScopeState,
  resolveRecurrenceScope,
} from '../recurrenceScope'

describe('recurring edit scope prompt', () => {
  it('defaults to this-instance and does not remember the last choice', async () => {
    const first = promptRecurrenceScope()
    expect(recurrenceScopeState.open).toBe(true)
    expect(recurrenceScopeState.selected).toBe(DEFAULT_RECURRENCE_SCOPE)

    recurrenceScopeState.selected = 'all'
    resolveRecurrenceScope(recurrenceScopeState.selected)
    await expect(first).resolves.toBe('all')
    expect(recurrenceScopeState.selected).toBe(DEFAULT_RECURRENCE_SCOPE)

    const second = promptRecurrenceScope()
    expect(recurrenceScopeState.selected).toBe('this')
    resolveRecurrenceScope(null)
    await expect(second).resolves.toBe(null)
  })
})
