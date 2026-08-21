import { addDaysYmd } from '@/lib/datetime'

export type EventTimePreset =
  'todayMorning' | 'todayAfternoon' | 'tomorrowMorning' | 'tomorrowAfternoon'

export interface EventTimePresetValue {
  start: string
  end: string
}

function dateInZone(value: Date, timeZone?: string): [number, number, number] {
  if (timeZone) {
    try {
      const parts = new Intl.DateTimeFormat('en', {
        timeZone,
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
      }).formatToParts(value)
      const part = (type: 'year' | 'month' | 'day') =>
        Number(parts.find((item) => item.type === type)?.value)
      const year = part('year')
      const month = part('month')
      const day = part('day')
      if (year && month && day) return [year, month, day]
    } catch {
      // Invalid or unsupported TZID: fall back to the browser's local date.
    }
  }
  return [value.getFullYear(), value.getMonth() + 1, value.getDate()]
}

function dateAfter(value: Date, days: number, timeZone?: string): string {
  const [year, month, day] = dateInZone(value, timeZone)
  const shifted = new Date(Date.UTC(year, month - 1, day + days, 12))
  return [
    shifted.getUTCFullYear(),
    String(shifted.getUTCMonth() + 1).padStart(2, '0'),
    String(shifted.getUTCDate()).padStart(2, '0'),
  ].join('-')
}

export function civilDateInZone(value: Date, timeZone?: string): string {
  return dateAfter(value, 0, timeZone)
}

export function isYmdToday(ymd: string, timeZone?: string, now: Date = new Date()): boolean {
  return Boolean(ymd) && ymd === civilDateInZone(now, timeZone)
}

/** 常用时段落在 `ymd` 这一天（「明天」= 次日），不改用系统今天。 */
export function eventTimePresetValueForDate(
  preset: EventTimePreset,
  ymd: string,
): EventTimePresetValue {
  const shift = preset.startsWith('tomorrow') ? 1 : 0
  const afternoon = preset.endsWith('Afternoon')
  const date = addDaysYmd(ymd, shift)
  const hour = afternoon ? 14 : 9
  return {
    start: `${date}T${String(hour).padStart(2, '0')}:00`,
    end: `${date}T${String(hour + 1).padStart(2, '0')}:00`,
  }
}

export function eventTimePresetValue(
  preset: EventTimePreset,
  now: Date = new Date(),
  timeZone?: string,
): EventTimePresetValue {
  return eventTimePresetValueForDate(preset, civilDateInZone(now, timeZone))
}
