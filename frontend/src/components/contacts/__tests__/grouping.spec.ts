import { describe, expect, it } from 'vitest'

import type { ContactListItemOut } from '@/api/contacts'
import { groupContacts, groupKey } from '@/components/contacts/grouping'

function item(over: Partial<ContactListItemOut> = {}): ContactListItemOut {
  return {
    id: 1,
    display_name: 'Ada',
    sort_name: 'ada',
    organization: null,
    nickname: null,
    notes: null,
    job_title: null,
    email: null,
    phone: null,
    tags: [],
    has_photo: false,
    photo_hash: null,
    collection_id: 1,
    ...over,
  }
}

describe('groupKey', () => {
  it('Latin Ada → A', () => {
    expect(groupKey(item({ display_name: 'Ada', sort_name: 'ada' }))).toBe('A')
  })

  it('Chinese 张三 / sort_name 张三 → Z', () => {
    expect(groupKey(item({ display_name: '张三', sort_name: '张三' }))).toBe('Z')
  })

  it('李四 → L', () => {
    expect(groupKey(item({ display_name: '李四', sort_name: '李四' }))).toBe('L')
  })

  it('digit → #', () => {
    expect(groupKey(item({ display_name: '7-Eleven', sort_name: '7-eleven' }))).toBe('#')
  })
})

describe('groupContacts', () => {
  it("two 张 don't make two groups", () => {
    const groups = groupContacts([
      item({ id: 1, display_name: '张三', sort_name: '张三' }),
      item({ id: 2, display_name: '张伟', sort_name: '张伟' }),
    ])
    expect(groups).toHaveLength(1)
    expect(groups[0]?.letter).toBe('Z')
    expect(groups[0]?.items.map((row) => row.id)).toEqual([1, 2])
  })
})
