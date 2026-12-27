import { describe, expect, it } from 'vitest'

import { invalidatePersonalData, queryKeys } from '@/api/queryKeys'
import { createQueryClient } from '@/lib/query'

describe('个人数据恢复', () => {
  it('同时刷新各类资源的列表和详情，保留无关的实例状态缓存', () => {
    const client = createQueryClient()
    const keys = [
      queryKeys.events.list({}),
      queryKeys.tasks.list({}),
      queryKeys.contacts.list({}),
      queryKeys.events.detail(1),
      queryKeys.tasks.detail('2'),
      queryKeys.contacts.detail(3),
      queryKeys.personal.resources.detail(1),
    ]
    for (const key of [...keys, queryKeys.system.health]) client.setQueryData(key, 'previous')

    invalidatePersonalData(client)

    for (const key of keys) expect(client.getQueryState(key)?.isInvalidated).toBe(true)
    expect(client.getQueryState(queryKeys.system.health)?.isInvalidated).toBe(false)
    client.clear()
  })
})
