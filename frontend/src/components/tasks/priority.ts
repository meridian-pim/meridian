export const PRIORITY_BANDS = ['high', 'medium', 'low', 'none'] as const

export type PriorityBand = (typeof PRIORITY_BANDS)[number]

export function isPriorityBand(value: string): value is PriorityBand {
  return (PRIORITY_BANDS as readonly string[]).includes(value)
}

/** iCalendar：0/空 = 无；1–4 高；5 中；6–9 低。 */
export function priorityBand(priority: number | null | undefined): PriorityBand {
  if (priority == null || priority === 0) return 'none'
  if (priority >= 1 && priority <= 4) return 'high'
  if (priority === 5) return 'medium'
  return 'low'
}

export function priorityToIcal(band: PriorityBand): number | null {
  if (band === 'none') return null
  if (band === 'high') return 1
  if (band === 'medium') return 5
  return 9
}
