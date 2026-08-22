import { describe, expect, it } from 'vitest'

import { packIntervals, snapMs } from './timePack'

describe('packIntervals', () => {
  it('puts sequential blocks in one column', () => {
    const packed = packIntervals([
      { id: 1, start: 0, end: 10 },
      { id: 2, start: 10, end: 20 },
    ])
    expect(packed.map((item) => [item.id, item.column, item.columns])).toEqual([
      [1, 0, 1],
      [2, 0, 1],
    ])
  })

  it('splits overlapping blocks across columns', () => {
    const packed = packIntervals([
      { id: 'a', start: 0, end: 20 },
      { id: 'b', start: 10, end: 30 },
    ])
    const first = packed[0]
    const second = packed[1]
    expect(first?.columns).toBe(2)
    expect(second?.columns).toBe(2)
    expect(first?.column).not.toBe(second?.column)
  })

  it('reuses a column after the previous block ends', () => {
    const packed = packIntervals([
      { id: 1, start: 0, end: 10 },
      { id: 2, start: 5, end: 15 },
      { id: 3, start: 10, end: 20 },
    ])
    expect(packed.find((item) => item.id === 3)?.column).toBe(0)
    expect(Math.max(...packed.map((item) => item.columns))).toBe(2)
  })
})

describe('snapMs', () => {
  it('snaps to 15 minutes', () => {
    expect(snapMs(Date.parse('2026-09-07T09:07:00+08:00'))).toBe(
      Date.parse('2026-09-07T09:00:00+08:00'),
    )
    expect(snapMs(Date.parse('2026-09-07T09:08:00+08:00'))).toBe(
      Date.parse('2026-09-07T09:15:00+08:00'),
    )
  })
})
