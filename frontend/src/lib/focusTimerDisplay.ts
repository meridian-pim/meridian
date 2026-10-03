/** Focus-mode timer display helpers (remaining / elapsed / clock). */

export type FocusDisplayMode = 'countdown' | 'clock'

export type FocusTimerFields = {
  started_at: string
  target_ended_at?: string | null
}

/** Remaining ms until `targetEndedAt`; negative when past the target. */
export function remainingMs(targetEndedAt: string, now: Date): number {
  const end = Date.parse(targetEndedAt)
  if (!Number.isFinite(end)) return 0
  return end - now.getTime()
}

/** Elapsed ms since `startedAt` (clamped at 0). */
export function elapsedMs(startedAt: string, now: Date): number {
  const start = Date.parse(startedAt)
  if (!Number.isFinite(start)) return 0
  return Math.max(0, now.getTime() - start)
}

/**
 * Primary focus timer value in ms for countdown mode:
 * remaining from `target_ended_at` when set, otherwise elapsed from `started_at`.
 */
export function focusCountdownMs(record: FocusTimerFields, now: Date): number {
  if (record.target_ended_at) return remainingMs(record.target_ended_at, now)
  return elapsedMs(record.started_at, now)
}

/**
 * Format a duration as `H:MM:SS` or `M:SS` / `MM:SS` with optional leading `-`
 * when `ms` is negative (overrun countdown).
 */
export function formatFocusTimer(ms: number): string {
  const negative = ms < 0
  const totalSec = Math.floor(Math.abs(ms) / 1000)
  const h = Math.floor(totalSec / 3600)
  const m = Math.floor((totalSec % 3600) / 60)
  const s = totalSec % 60
  const body =
    h > 0
      ? `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
      : `${m}:${String(s).padStart(2, '0')}`
  return negative ? `-${body}` : body
}

/** Local wall-clock time with seconds, e.g. `14:05:09`. */
export function formatFocusClock(now: Date, locale?: string): string {
  return new Intl.DateTimeFormat(locale, {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  }).format(now)
}
