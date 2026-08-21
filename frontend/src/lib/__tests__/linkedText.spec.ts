import { describe, expect, it } from 'vitest'

import { parseLinkedText } from '@/lib/linkedText'

describe('parseLinkedText', () => {
  it('解析 @mention (kind.collection.id)', () => {
    expect(parseLinkedText('@Alice (event.1.42)')).toEqual([
      {
        kind: 'mention',
        text: '@Alice (event.1.42)',
        mentionKind: 'event',
        collectionId: 1,
        id: 42,
      },
    ])
  })

  it('解析 #tag 并归一化名字', () => {
    expect(parseLinkedText('#Work-Tag')).toEqual([
      { kind: 'tag', text: '#Work-Tag', tag: 'work-tag' },
    ])
  })

  it('混排正文、提及与标签', () => {
    expect(parseLinkedText('See @Bob (task.3.9) and #Focus tomorrow')).toEqual([
      { kind: 'text', text: 'See ' },
      {
        kind: 'mention',
        text: '@Bob (task.3.9)',
        mentionKind: 'task',
        collectionId: 3,
        id: 9,
      },
      { kind: 'text', text: ' and ' },
      { kind: 'tag', text: '#Focus', tag: 'focus' },
      { kind: 'text', text: ' tomorrow' },
    ])
  })
})
