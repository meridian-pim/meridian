/**
 * 把 `users.week_start`（ISO 1=周一 … 7=周日）转成 FullCalendar `firstDay`
 * （0=周日 … 6=周六）。见 docs/11-ui-design.md 11.4a。
 *
 * 日历与设置页共用，不要在组件里就地转换。非法值回落到周一
 * （与后端默认 `week_start = 1` 一致）。
 */
export function weekStartToFirstDay(weekStart: number): number {
  if (weekStart === 7) return 0
  if (weekStart >= 1 && weekStart <= 6) return weekStart
  return 1
}
