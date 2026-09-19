import { describe, expect, it } from 'vitest'

import { linkifyMentions, mentionHref } from '@/lib/markdown/mentionLinks'

describe('linkifyMentions', () => {
  it('把合法 mention 换成 markdown 链接，保留 # 给标题', () => {
    const source = '见 @Alice (event.1.42) 和 #Focus'
    expect(linkifyMentions(source, mentionHref)).toBe(
      '见 [@Alice (event.1.42)](/app/calendar?id=42&calendar=1) 和 #Focus',
    )
  })

  it('待办和联系人走对应路径', () => {
    expect(linkifyMentions('@Bob (task.3.9)', mentionHref)).toBe(
      '[@Bob (task.3.9)](/app/tasks?id=9)',
    )
    expect(linkifyMentions('@张三 (contact.3.16)', mentionHref)).toBe(
      '[@张三 (contact.3.16)](/app/contacts/16)',
    )
  })

  it('非法括号不改写', () => {
    expect(linkifyMentions('see @nobody', mentionHref)).toBe('see @nobody')
  })
})
