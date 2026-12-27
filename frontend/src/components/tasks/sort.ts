import { accountPreferenceKey } from '@/lib/accountPreferences'

/**
 * 待办多键排序（前后端同一字段名）。
 *
 * - `priority`：iCal 数字。`null` 或 `0` 视为空。数字越小优先级越高。`asc` = 1 在 9 前（高在前）。
 * - `start`：`instance_start` ISO 字符串。
 * - `end`：`instance_end ?? due`。
 * - 空值永远排最后，与 dir 无关。
 * - 键比完仍平：`summary` 用 `localeCompare(..., 'zh')`，再 `id`。
 * - `keys` 为空：调用方走 grouping 的 `sortItems`（due key 再 summary）。
 */

export type TaskSortField = 'priority' | 'start' | 'end'
export type TaskSortDir = 'asc' | 'desc'
export interface TaskSortKey {
  field: TaskSortField
  dir: TaskSortDir
}
export interface TaskSortConfig {
  keys: TaskSortKey[]
  presetId: number | null
}

export const TASK_SORT_FIELDS = ['priority', 'start', 'end'] as const
export const TASK_SORT_STORAGE_KEY = 'meridian.taskSort'

const EMPTY: TaskSortConfig = { keys: [], presetId: null }

export interface TaskSortable {
  id: number | string
  summary: string | null
  priority: number | null
  instance_start: string | null
  instance_end: string | null
  due: string | null
}

function isField(value: unknown): value is TaskSortField {
  return value === 'priority' || value === 'start' || value === 'end'
}

function isDir(value: unknown): value is TaskSortDir {
  return value === 'asc' || value === 'desc'
}

export function readTaskSort(): TaskSortConfig {
  const raw = localStorage.getItem(accountPreferenceKey(TASK_SORT_STORAGE_KEY))
  if (!raw) return { keys: [], presetId: null }
  try {
    const parsed: unknown = JSON.parse(raw)
    if (parsed == null || typeof parsed !== 'object') return { ...EMPTY }
    const keysRaw = (parsed as { keys?: unknown }).keys
    if (!Array.isArray(keysRaw)) return { ...EMPTY }
    const keys: TaskSortKey[] = []
    for (const item of keysRaw) {
      if (item == null || typeof item !== 'object') return { ...EMPTY }
      const field = (item as { field?: unknown }).field
      const dir = (item as { dir?: unknown }).dir
      if (!isField(field) || !isDir(dir)) return { ...EMPTY }
      keys.push({ field, dir })
    }
    const presetId = (parsed as { presetId?: unknown }).presetId
    return { keys, presetId: typeof presetId === 'number' ? presetId : null }
  } catch {
    return { ...EMPTY }
  }
}

export function writeTaskSort(config: TaskSortConfig): void {
  localStorage.setItem(accountPreferenceKey(TASK_SORT_STORAGE_KEY), JSON.stringify(config))
}

function fieldValue(item: TaskSortable, field: TaskSortField): number | string | null {
  if (field === 'priority') {
    const value = item.priority
    return value == null || value === 0 ? null : value
  }
  if (field === 'start') {
    const value = item.instance_start
    return value == null || value === '' ? null : value
  }
  const value = item.instance_end ?? item.due
  return value == null || value === '' ? null : value
}

export function compareTasks(a: TaskSortable, b: TaskSortable, keys: readonly TaskSortKey[]): number {
  for (const key of keys) {
    const va = fieldValue(a, key.field)
    const vb = fieldValue(b, key.field)
    if (va == null && vb == null) continue
    if (va == null) return 1
    if (vb == null) return -1
    const cmp = va < vb ? -1 : va > vb ? 1 : 0
    if (cmp !== 0) return key.dir === 'desc' ? -cmp : cmp
  }
  const bySummary = (a.summary ?? '').localeCompare(b.summary ?? '', 'zh')
  if (bySummary !== 0) return bySummary
  return compareIds(a.id, b.id)
}

function compareIds(a: number | string, b: number | string): number {
  if (typeof a === 'number' && typeof b === 'number') return a - b
  return String(a).localeCompare(String(b))
}

export function sortTaskItems<T extends TaskSortable>(items: readonly T[], keys: readonly TaskSortKey[]): T[] {
  return [...items].sort((a, b) => compareTasks(a, b, keys))
}
