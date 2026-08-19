import { describe, expect, it } from 'vitest'

import { buildEventPatch } from '../eventPatch'

describe('buildEventPatch reminder_minutes', () => {
  it('omits reminder_minutes when the control was not touched', () => {
    const body = buildEventPatch({
      summary: 'new title',
      reminderDirty: false,
      reminderMinutes: 15,
      alarmComplexity: 'simple',
      scope: 'all',
      recurrenceId: null,
    })
    expect(body.reminder_minutes).toBeUndefined()
    expect(body.summary).toBe('new title')
    expect(body.scope).toBe('all')
  })

  it('omits reminder_minutes for complex alarms even when dirty', () => {
    const body = buildEventPatch({
      reminderDirty: true,
      reminderMinutes: 0,
      alarmComplexity: 'complex',
      scope: 'all',
      recurrenceId: null,
    })
    expect(body.reminder_minutes).toBeUndefined()
  })

  it('includes reminder_minutes when the user changed a simple alarm on the whole series', () => {
    const body = buildEventPatch({
      reminderDirty: true,
      reminderMinutes: 0,
      alarmComplexity: 'simple',
      scope: 'all',
      recurrenceId: null,
    })
    expect(body.reminder_minutes).toBe(0)
  })

  it('does not send reminder_minutes for this-instance edits', () => {
    const body = buildEventPatch({
      reminderDirty: true,
      reminderMinutes: 10,
      alarmComplexity: 'simple',
      scope: 'this',
      recurrenceId: '20260819T010000Z',
    })
    expect(body.reminder_minutes).toBeUndefined()
    expect(body.recurrence_id).toBe('20260819T010000Z')
  })
})
