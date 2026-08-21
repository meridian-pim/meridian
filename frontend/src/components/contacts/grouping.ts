import type { ContactListItemOut } from '@/api/contacts'

export interface ContactLetterGroup {
  letter: string
  items: ContactListItemOut[]
}

const LATIN = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'
export const LETTER_INDEX = [...LATIN, '#']

const CJK_LETTERS = 'ABCDEFGHJKLMNOPQRSTWXYZ'
// CJK pinyin first-letter GB-style boundaries (first char of each letter's pinyin range).
// Compare with localeCompare zh-CN: char >= boundary[i] && char < boundary[i+1] → that letter.
const CJK_START = '啊芭擦搭蛾发噶哈击喀垃妈拿哦啪期然撒塌挖昔压匝'

function cjkLetter(ch: string): string {
  let i = 0
  for (let j = 1; j < CJK_START.length; j++) {
    if (ch.localeCompare(CJK_START[j]!, 'zh-CN') >= 0) i = j
    else break
  }
  return CJK_LETTERS[i] ?? '#'
}

export function groupKey(item: ContactListItemOut): string {
  const source = (item.sort_name || item.display_name || '').trim()
  if (!source) return '#'
  const first = source[0]
  if (!first) return '#'
  if (/[a-z]/i.test(first)) return first.toUpperCase()
  if (/[0-9]/.test(first)) return '#'
  const code = first.codePointAt(0) ?? 0
  if (code >= 0x4e00 && code <= 0x9fff) return cjkLetter(first)
  return '#'
}

export function groupContacts(items: ContactListItemOut[]): ContactLetterGroup[] {
  const map = new Map<string, ContactListItemOut[]>()
  for (const item of items) {
    const letter = groupKey(item)
    const bucket = map.get(letter)
    if (bucket) bucket.push(item)
    else map.set(letter, [item])
  }
  const letters = [...map.keys()].sort((a, b) => {
    if (a === '#') return 1
    if (b === '#') return -1
    return a.localeCompare(b, 'zh-CN')
  })
  return letters.map((letter) => {
    const bucket = map.get(letter) ?? []
    bucket.sort((a, b) =>
      (a.sort_name || a.display_name || '').localeCompare(
        b.sort_name || b.display_name || '',
        'zh-CN',
      ),
    )
    return { letter, items: bucket }
  })
}

export function contactInitials(name: string | null | undefined): string {
  const trimmed = (name ?? '').trim()
  if (!trimmed) return '?'
  const first = trimmed[0]
  return first ? first.toUpperCase() : '?'
}
