import { describe, expect, it } from 'vitest'

import { unique } from '../../../e2e/helpers/unique'

describe('E2E 标识', () => {
  it('保留前缀、时间戳和六位随机后缀', () => {
    expect(unique('allday-layout')).toMatch(/^allday-layout-\d{13}-[0-9a-f]{6}$/)
    expect(unique('e2eg').replaceAll('-', '').slice(0, 32)).toMatch(/^e2eg\d{13}[0-9a-f]{6}$/)
  })
})
