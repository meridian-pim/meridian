export function recordDurationMs(
  startedAt: string,
  endedAt: string | null,
  now: Date,
): number {
  const start = Date.parse(startedAt)
  const end = endedAt ? Date.parse(endedAt) : now.getTime()
  if (!Number.isFinite(start) || !Number.isFinite(end)) return 0
  return Math.max(0, end - start)
}

export function formatDurationParts(ms: number): { h: number; m: number } {
  const totalMinutes = Math.max(0, Math.round(ms / 60_000))
  return { h: Math.floor(totalMinutes / 60), m: totalMinutes % 60 }
}
