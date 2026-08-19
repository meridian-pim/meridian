import type { TrashEntryKind } from '@/api/trash'

export const TRASH_KINDS: readonly TrashEntryKind[] = ['event', 'task', 'contact', 'journal', 'other']

export function isTrashKind(value: string): value is TrashEntryKind {
  return (
    value === 'event' ||
    value === 'task' ||
    value === 'contact' ||
    value === 'journal' ||
    value === 'other'
  )
}

export function trashKindLabelKey(kind: TrashEntryKind): `app.trash.kind.${TrashEntryKind}` {
  return `app.trash.kind.${kind}`
}

export function displayTrashTitle(title: string | null | undefined, untitled: string): string {
  const trimmed = title?.trim()
  return trimmed && trimmed.length > 0 ? trimmed : untitled
}
