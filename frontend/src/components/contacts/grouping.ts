import type { ContactListItemOut } from '@/api/contacts'

export interface ContactLetterGroup {
  letter: string
  items: ContactListItemOut[]
}

function groupKey(item: ContactListItemOut): string {
  const source = (item.sort_name || item.display_name || '').trim()
  if (!source) return '#'
  const first = source[0]
  if (!first) return '#'
  if (/[a-z]/i.test(first)) return first.toUpperCase()
  if (/[0-9]/.test(first)) return '#'
  return first.toUpperCase()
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
    return a.localeCompare(b, undefined, { sensitivity: 'base' })
  })
  return letters.map((letter) => ({ letter, items: map.get(letter) ?? [] }))
}

export function contactInitials(name: string | null | undefined): string {
  const trimmed = (name ?? '').trim()
  if (!trimmed) return '?'
  const first = trimmed[0]
  return first ? first.toUpperCase() : '?'
}
