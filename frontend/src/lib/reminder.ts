export type AlarmComplexity = 'none' | 'simple' | 'complex'

/** 选择器里的预设。`null` = 无提醒；`0` = 准时提醒。 */
export const REMINDER_PRESET_MINUTES = [null, 0, 5, 10, 15, 30, 60, 1440] as const

export type ReminderPresetMinutes = (typeof REMINDER_PRESET_MINUTES)[number]

export function isReminderPreset(minutes: number | null): boolean {
  return (REMINDER_PRESET_MINUTES as readonly (number | null)[]).includes(minutes)
}

/**
 * 只在用户动过提醒控件时把字段放进 PATCH。complex 状态下永远不要带这个字段。
 */
export function reminderPatchField(
  dirty: boolean,
  minutes: number | null,
  complexity: AlarmComplexity,
): { reminder_minutes: number | null } | Record<string, never> {
  if (!dirty || complexity === 'complex') return {}
  return { reminder_minutes: minutes }
}
