import type { EventOccurrenceOut } from '@/api/events'
import type { TaskOccurrenceOut } from '@/api/tasks'
import type { TimeRecordOut } from '@/api/time'
import { packIntervals } from '@/lib/timePack'

export interface TrackItem {
  id: string
  start: number
  end: number
  title: string
  tags: string[]
  color?: string | null
  plan?: EventOccurrenceOut | TaskOccurrenceOut
  record?: TimeRecordOut
  link?: string
  draft?: boolean
}

export function plannedItems(events: EventOccurrenceOut[], tasks: TaskOccurrenceOut[]) {
  const items: TrackItem[] = []
  function append(plan: EventOccurrenceOut | TaskOccurrenceOut, type: 'VEVENT' | 'VTODO') {
    if (plan.is_all_day || plan.overlay_hidden || ('undated' in plan && plan.undated)) return
    const start = Date.parse(plan.instance_start ?? plan.due ?? '')
    const end = Date.parse(plan.instance_end ?? '')
    if (!Number.isFinite(start) || (type === 'VEVENT' && !(end > start))) return
    // 带有时间点的待办只绘制标记，不虚增半小时计划时长。
    const resource = type + ':' + plan.id
    items.push({
      id: resource + ':' + (plan.recurrence_id ?? ''),
      start,
      end: end > start ? end : start,
      plan,
      title: plan.summary ?? '',
      color: plan.collection_color,
      tags: plan.tags,
      // 工时只有资源编号，不能把系列工时分配给某个实例。
      link: plan.is_recurring || plan.recurrence_id != null ? undefined : resource,
    })
  }
  for (const event of events) append(event, 'VEVENT')
  for (const task of tasks) append(task, 'VTODO')
  return items
}

export function recordLink(row: TimeRecordOut) {
  if (row.linked_resource_id == null || !row.linked_component_type) return
  return row.linked_component_type + ':' + row.linked_resource_id
}

export function overlapMs(start: number, end: number, from: number, to: number) {
  return Math.max(0, Math.min(end, to) - Math.max(start, from))
}

export const hour = 3600000
export const scale = 72 / hour

// 先按命中的账号民用日分桶，避免长范围反复扫描全部记录。
export function groupDays(starts: number[], items: TrackItem[]) {
  const days = starts.map((): TrackItem[] => [])
  for (const item of items) {
    let left = 0
    let right = starts.length
    while (left < right) {
      const mid = Math.floor((left + right) / 2)
      if (starts[mid]! <= item.start) left = mid + 1
      else right = mid
    }
    for (let i = Math.max(0, left - 1); i < starts.length; i++) {
      if (starts[i]! >= item.end && starts[i] !== item.start) break
      days[i]!.push(item)
    }
  }
  return days
}

/** 时间条按原始区间排布，标签单独避让，两轨共用同一日高度。 */
export function layoutLane(items: TrackItem[], from: number, to: number) {
  const clips = items
    .filter((item) => item.start < to && (item.end > from || item.start >= from))
    .map((item) => ({
      ...item,
      start: Math.max(from, item.start),
      end: Math.min(to, item.end),
      source: item,
    }))
  let next = 0
  const blocks = packIntervals(clips).map((item) => {
    const top = (item.start - from) * scale
    const height = (item.end - item.start) * scale
    const label = Math.max(next, top)
    const size = height >= 71 ? 68 : 44
    next = label + size + 3
    return { ...item, top, height, label, size, anchorStart: top, anchorEnd: top + height }
  })

  // 重叠组从最后一张卡向前分配连接区间。按剩余条数预留空间，
  // 即使多个起点相同或长条包住短条，锚段也按卡片顺序落在各自实体条上。
  let groupStart = 0
  while (groupStart < blocks.length) {
    let stop = groupStart + 1
    let until = blocks[groupStart]!.end
    while (stop < blocks.length && blocks[stop]!.start < until) {
      until = Math.max(until, blocks[stop]!.end)
      stop++
    }
    let ceiling = Infinity
    for (let index = stop - 1; index >= groupStart; index--) {
      const block = blocks[index]!
      const room = Math.max(0, Math.min(block.anchorEnd, ceiling) - block.top)
      const share = room / (index - groupStart + 1)
      block.anchorEnd = block.top + room
      block.anchorStart = block.anchorEnd - share
      if (index > groupStart) {
        // 起点非常近时，间隙也只占前面可用空间的一份，不能吃掉实体条的锚段。
        const remaining = block.anchorStart - blocks[index - 1]!.top
        const gap = Math.min(2, share / 4, remaining / (index - groupStart + 1))
        ceiling = block.anchorStart - gap
      }
    }
    groupStart = stop
  }
  return { blocks, height: Math.max(next, Math.round((to - from) * scale)) }
}

/** 横向坐标从两轨中线向外量，计划轨在渲染时镜像。 */
export function trackGeometry(
  block: ReturnType<typeof layoutLane>['blocks'][number],
  laneWidth: number,
) {
  const { column, columns, label, size, anchorStart, anchorEnd } = block
  const compact = laneWidth < 230
  const slot = Math.min(
    laneWidth * (columns > 6 ? 0.32 : 0.26),
    Math.max(compact ? 22 : 44, columns * 5),
  )
  const transition = Math.min(compact ? 16 : 38, laneWidth * 0.12)
  const cell = slot / columns
  const width = Math.min(compact ? 8 : 14, Math.max(cell * 0.58, cell - 2))
  const left = 2 + column * cell + (cell - width) * (columns === 1 ? 0.28 : 0.5)
  const edge = left + width * 0.9
  const card = 2 + slot + transition
  // 卡片与带共用一条闭合轮廓，控制点与各自端点等高，避免短段反折。
  const bend = 2 + slot + transition * 0.45
  const outer = laneWidth - 4.5
  const top = label + 0.5
  const bottom = label + size - 0.5
  const radius = 5
  const path = [
    `M ${edge} ${anchorStart} C ${card - transition} ${anchorStart} ${bend} ${top} ${card} ${top}`,
    `H ${outer - radius} Q ${outer} ${top} ${outer} ${top + radius}`,
    `V ${bottom - radius} Q ${outer} ${bottom} ${outer - radius} ${bottom}`,
    `H ${card} C ${bend} ${bottom} ${card - transition} ${anchorEnd} ${edge} ${anchorEnd} Z`,
  ].join(' ')
  return { left, width, card, path }
}
