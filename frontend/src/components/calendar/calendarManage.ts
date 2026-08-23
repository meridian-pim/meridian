import type { Collection } from '@/api/collections'
import { isTagHexColor } from '@/lib/tags'

export const PRESETS = [
  '#e11d48',
  '#f97316',
  '#eab308',
  '#22c55e',
  '#0d9488',
  '#2563eb',
  '#7c3aed',
  '#db2777',
]

export function canRename(item: Pick<Collection, 'source_type' | 'writable'>): boolean {
  return item.source_type === 'local' && item.writable
}

export function sourceLabel(item: Pick<Collection, 'source_type'>): string {
  if (item.source_type === 'external') return 'app.calendar.manage.sourceExternal'
  if (item.source_type === 'generated') return 'app.calendar.manage.sourceGenerated'
  return 'app.calendar.manage.sourceLocal'
}

export function applyHex(raw: string, apply: (color: string | null) => void): void {
  const value = raw.trim()
  if (value === '') {
    apply(null)
    return
  }
  if (isTagHexColor(value)) apply(value)
}
