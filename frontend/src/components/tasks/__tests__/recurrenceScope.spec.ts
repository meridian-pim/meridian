import { describe, expect, it } from 'vitest'

import { askRecurrenceScope, recurrenceScopeState, resolveRecurrenceScope } from '@/components/tasks/useRecurrenceScope'

describe('askRecurrenceScope', () => {
  it('没有实例 id 时打开对话框并按全部处理', async () => {
    const pending = askRecurrenceScope(false)
    expect(recurrenceScopeState.open).toBe(true)
    expect(recurrenceScopeState.hasRecurrenceId).toBe(false)
    resolveRecurrenceScope('all')
    await expect(pending).resolves.toBe('all')
    expect(recurrenceScopeState.open).toBe(false)
  })
})
