export interface TimeInterval {
  id: number | string
  start: number
  end: number
}

export type PackedTimeInterval<T extends TimeInterval> = T & {
  column: number
  columns: number
}

/** 贪心列打包：按开始时间放入最早空闲列，再按重叠连通块写 columns。 */
export function packIntervals<T extends TimeInterval>(items: T[]): PackedTimeInterval<T>[] {
  const sorted = [...items].sort((a, b) => {
    if (a.start !== b.start) return a.start - b.start
    if (a.end !== b.end) return a.end - b.end
    return String(a.id).localeCompare(String(b.id))
  })
  const colEnds: number[] = []
  const placed: PackedTimeInterval<T>[] = sorted.map((item) => {
    let column = colEnds.findIndex((end) => end <= item.start)
    if (column === -1) {
      column = colEnds.length
      colEnds.push(item.end)
    } else {
      colEnds[column] = item.end
    }
    return { ...item, column, columns: 1 }
  })

  let index = 0
  while (index < placed.length) {
    const first = placed[index]
    if (!first) break
    let groupEnd = first.end
    let next = index + 1
    while (next < placed.length) {
      const candidate = placed[next]
      if (!candidate || candidate.start >= groupEnd) break
      groupEnd = Math.max(groupEnd, candidate.end)
      next += 1
    }
    const group = placed.slice(index, next)
    const columns = Math.max(...group.map((item) => item.column)) + 1
    for (const item of group) item.columns = columns
    index = next
  }
  return placed
}

export function snapMs(ms: number, stepMinutes = 15): number {
  const step = stepMinutes * 60_000
  return Math.round(ms / step) * step
}
