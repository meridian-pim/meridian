import { parseLinkedText } from '@/lib/linkedText'

export type MentionHref = (
  kind: 'event' | 'task' | 'contact',
  collectionId: number,
  id: number,
) => string

function escapeLinkText(text: string): string {
  return text.replace(/\\/g, '\\\\').replace(/\[/g, '\\[').replace(/\]/g, '\\]')
}

/** 只把合法 `@… (type.collection.id)` 换成 markdown 链接；`#` 留给 GFM 标题。 */
export function linkifyMentions(text: string, hrefFor: MentionHref): string {
  return parseLinkedText(text)
    .map((segment) => {
      if (
        segment.kind === 'mention' &&
        segment.mentionKind &&
        segment.collectionId != null &&
        segment.id != null
      ) {
        const href = hrefFor(segment.mentionKind, segment.collectionId, segment.id)
        return `[${escapeLinkText(segment.text)}](${href})`
      }
      return segment.text
    })
    .join('')
}

export function mentionHref(
  kind: 'event' | 'task' | 'contact',
  collectionId: number,
  id: number,
): string {
  if (kind === 'event') return `/app/calendar?id=${id}&calendar=${collectionId}`
  if (kind === 'task') return `/app/tasks?id=${id}`
  return `/app/contacts/${id}`
}
