function isLeapYear(year: number): boolean {
  return year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0)
}

/** Same as backend `observed_date`: Feb 29 on a non-leap year → Feb 28. */
function observedYmd(year: number, month: number, day: number): string {
  const d = month === 2 && day === 29 && !isLeapYear(year) ? 28 : day
  return `${year}-${String(month).padStart(2, '0')}-${String(d).padStart(2, '0')}`
}

/** Next observed `YYYY-MM-DD` for month/day relative to `todayYmd` (already in-zone). */
export function nextHighlightYmd(month: number, day: number, todayYmd: string): string {
  const year = Number(todayYmd.slice(0, 4))
  const thisYear = observedYmd(year, month, day)
  if (thisYear >= todayYmd) return thisYear
  return observedYmd(year + 1, month, day)
}
