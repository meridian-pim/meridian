/** 快捷创建默认日历：侧栏当前勾选里的第一个可写，而不是列表顺序第一个。 */
export function firstVisibleWritableCalendarId(
  writableIds: readonly number[],
  isVisible: (id: number) => boolean,
): number | null {
  const visible = writableIds.find((id) => isVisible(id))
  return visible ?? writableIds[0] ?? null
}
