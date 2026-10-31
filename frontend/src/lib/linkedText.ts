import { normalizeTagName } from '@/lib/tags'

export const LINKED_TEXT_PATTERN =
  /(@[^@\n]*?\s*\((event|task|contact)\.(\d+)\.(\d+)\)|#([\p{L}\p{N}_-]+))/gu

export type LinkedTextKind = 'text' | 'tag' | 'mention'

export type LinkedTextSegment = {
  kind: LinkedTextKind
  text: string
  tag?: string
  mentionKind?: 'event' | 'task' | 'contact'
  collectionId?: number
  id?: number
}

export function parseLinkedText(text: string): LinkedTextSegment[] {
  const result: LinkedTextSegment[] = []
  // nosemgrep: eslint.detect-non-literal-regexp
  const pattern = new RegExp(LINKED_TEXT_PATTERN.source, LINKED_TEXT_PATTERN.flags)
  let cursor = 0
  for (const match of text.matchAll(pattern)) {
    const start = match.index ?? 0
    if (start > cursor) {
      result.push({ kind: 'text', text: text.slice(cursor, start) })
    }
    const token = match[0]
    const mentionKind = match[2] as 'event' | 'task' | 'contact' | undefined
    if (mentionKind && match[3] && match[4]) {
      result.push({
        kind: 'mention',
        text: token,
        mentionKind,
        collectionId: Number(match[3]),
        id: Number(match[4]),
      })
    } else {
      const display = match[5] ?? token.slice(1)
      result.push({
        kind: 'tag',
        text: token,
        tag: normalizeTagName(display),
      })
    }
    cursor = start + token.length
  }
  if (cursor < text.length) {
    result.push({ kind: 'text', text: text.slice(cursor) })
  }
  return result
}
