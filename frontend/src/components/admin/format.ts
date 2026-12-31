export function formatDateTime(
  value: string | null | undefined,
  locale: string,
  timeZone?: string,
): string {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '—'
  return new Intl.DateTimeFormat(locale, {
    dateStyle: 'medium',
    timeStyle: 'short',
    timeZone,
  }).format(date)
}

export function formatUnknown(value: string | null | undefined, unknownLabel: string): string {
  if (value == null || value.trim() === '') return unknownLabel
  return value
}

export function formatInteger(value: number, locale: string): string {
  return new Intl.NumberFormat(locale).format(value)
}

export function formatBytes(value: number, locale: string): string {
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  let size = value
  let unit = 0
  while (size >= 1024 && unit < units.length - 1) {
    size /= 1024
    unit += 1
  }
  const formatted = new Intl.NumberFormat(locale, {
    maximumFractionDigits: unit === 0 ? 0 : 1,
  }).format(size)
  return `${formatted} ${units[unit]}`
}

export function formatDurationMs(value: number | null | undefined, locale: string): string {
  if (value == null) return '—'
  if (value < 1000) {
    return `${new Intl.NumberFormat(locale).format(value)} ms`
  }
  const seconds = value / 1000
  return `${new Intl.NumberFormat(locale, { maximumFractionDigits: 1 }).format(seconds)} s`
}
