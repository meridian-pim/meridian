import { describe, expect, it } from 'vitest'

import { cn } from '@/lib/utils'

describe('cn', () => {
  it('拼接类名', () => {
    expect(cn('px-2', 'py-1')).toBe('px-2 py-1')
  })

  it('后写的同类工具类覆盖先写的', () => {
    expect(cn('px-2', 'px-4')).toBe('px-4')
  })

  it('忽略假值', () => {
    expect(cn('px-2', false, undefined, null, 'py-1')).toBe('px-2 py-1')
  })

  it('支持条件对象与数组', () => {
    expect(cn(['px-2', { 'text-brand': true, hidden: false }])).toBe('px-2 text-brand')
  })
})
