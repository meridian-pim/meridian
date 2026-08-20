import { describe, expect, it } from 'vitest'

import { reminderPatchField } from '@/lib/reminder'

describe('reminderPatchField', () => {
  it('没动过控件时不进 PATCH', () => {
    expect(reminderPatchField(false, 15, 'simple')).toEqual({})
  })

  it('complex 永远不进 PATCH', () => {
    expect(reminderPatchField(true, 15, 'complex')).toEqual({})
    expect(reminderPatchField(true, null, 'complex')).toEqual({})
  })

  it('用户改过才带 reminder_minutes，0 也要带', () => {
    expect(reminderPatchField(true, 0, 'simple')).toEqual({ reminder_minutes: 0 })
    expect(reminderPatchField(true, null, 'none')).toEqual({ reminder_minutes: null })
  })
})
