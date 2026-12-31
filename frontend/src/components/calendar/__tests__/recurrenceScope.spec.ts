import * as taskScope from '../../tasks/useRecurrenceScope'
import { describe, expect, it } from 'vitest'

import {
  DEFAULT_RECURRENCE_SCOPE,
  promptRecurrenceScope,
  recurrenceScopeState,
  resolveRecurrenceScope,
} from '../recurrenceScope'

describe('recurring edit scope prompt', () => {
  it('requires explicit whole-series confirmation for project changes only', async () => {
    const event = promptRecurrenceScope({ projectSeriesOnly: true, reminderSeriesOnly: true })
    expect(recurrenceScopeState.selected).toBe('all')
    resolveRecurrenceScope('this')
    await expect(event).resolves.toBeNull()
    const task = taskScope.askRecurrenceScope(true, true)
    expect(taskScope.recurrenceScopeState.hasRecurrenceId).toBe(false)
    taskScope.resolveRecurrenceScope('all')
    await expect(task).resolves.toBe('all')
    const next = taskScope.askRecurrenceScope(true)
    expect(taskScope.recurrenceScopeState.hasRecurrenceId).toBe(true)
    taskScope.resolveRecurrenceScope('this')
    await expect(next).resolves.toBe('this')
  })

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
    expect(recurrenceScopeState.thisDisabled).toBe(false)
    resolveRecurrenceScope(null)
    await expect(second).resolves.toBe(null)
  })

  it('defaults to this_and_future and disables this-instance when reminder is series-only', async () => {
    const pending = promptRecurrenceScope({ reminderSeriesOnly: true })
    expect(recurrenceScopeState.open).toBe(true)
    expect(recurrenceScopeState.selected).toBe('this_and_future')
    expect(recurrenceScopeState.thisDisabled).toBe(true)

    resolveRecurrenceScope(recurrenceScopeState.selected)
    await expect(pending).resolves.toBe('this_and_future')
    expect(recurrenceScopeState.selected).toBe(DEFAULT_RECURRENCE_SCOPE)
    expect(recurrenceScopeState.thisDisabled).toBe(false)
  })
})
