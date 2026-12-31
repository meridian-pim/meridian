import type { ComputedRef, InjectionKey } from 'vue'
import type { TaskLink, TaskOccurrenceOut } from '@/api/tasks'
import type { TaskGroup } from './grouping'

export interface TreeRow {
  depth: number
  count: number
  collapsed: boolean
}

export interface TaskOrganizationActions {
  ready: ComputedRef<boolean>
  drafts: Map<number, { parent: TaskOccurrenceOut; summary: string; busy: boolean }>
  add: (item: TaskOccurrenceOut, summary: string) => Promise<boolean>
  links: ComputedRef<Map<number, TaskLink>>
  projects: ComputedRef<Map<number, string>>
  edit: (item: TaskOccurrenceOut) => void
}

export const taskOrganizationKey: InjectionKey<TaskOrganizationActions> = Symbol('taskOrganization')

// 只嵌套当前结果中的单一实例。筛选、分页、折叠已完成组都不能让孤立子项消失。
export function taskTree(
  groups: TaskGroup[],
  links: Map<number, TaskLink>,
  collapsed: Set<number>,
) {
  const rows = new Map<number, TreeRow>()
  const owners = new Map<number, TaskGroup>()
  const children = new Map<number, TaskOccurrenceOut[]>()
  const nested = new Set<number>()
  for (const group of groups) {
    for (const item of group.items) {
      if (typeof item.id === 'number' && !item.is_recurring) owners.set(item.id, group)
    }
  }
  for (const group of groups) {
    for (const item of group.items) {
      if (typeof item.id !== 'number' || item.is_recurring) continue
      const parent = links.get(item.id)?.parent_id
      if (parent == null) continue
      const owner = owners.get(parent)
      if (!owner || (owner.kind === 'completed') !== (group.kind === 'completed')) continue
      const list = children.get(parent) ?? []
      list.push(item)
      children.set(parent, list)
      nested.add(item.id)
    }
  }
  const result: TaskGroup[] = []
  for (const group of groups) {
    const items: TaskOccurrenceOut[] = []
    for (const root of group.items) {
      if (typeof root.id === 'number' && nested.has(root.id)) continue
      const stack = [{ item: root, depth: 0 }]
      while (stack.length) {
        const entry = stack.pop()!
        const { item, depth } = entry
        items.push(item)
        if (typeof item.id !== 'number' || item.is_recurring) continue
        const list = children.get(item.id) ?? []
        const closed = collapsed.has(item.id)
        rows.set(item.id, { depth, count: list.length, collapsed: closed })
        if (!closed) {
          for (let i = list.length - 1; i >= 0; i--)
            stack.push({ item: list[i]!, depth: depth + 1 })
        }
      }
    }
    if (items.length || group.kind === 'completed') result.push({ ...group, items })
  }
  return { groups: result, rows }
}
