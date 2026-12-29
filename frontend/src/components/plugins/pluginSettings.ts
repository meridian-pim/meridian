import type { AdminSettingOut, SettingScalar } from '@/api/admin'
import type { PluginSettingOut, PluginSettingValue } from '@/api/plugins'

/** 宿主启用旗标，走 PATCH /admin/plugins/{id}，不要当成描述符行。 */
export const PLUGIN_ENABLED_KEY = 'enabled'

export interface PluginSaveError {
  field?: string
  message: string
}

export function pluginSettingToRow(setting: PluginSettingOut): AdminSettingOut {
  return {
    key: setting.key,
    group: 'plugin',
    value: scalarValue(setting.value),
    default: scalarValue(setting.default),
    type: setting.type,
    allowed_values: setting.allowed_values ?? null,
    minimum: setting.minimum ?? null,
    maximum: setting.maximum ?? null,
    description: setting.description,
    notes: setting.notes ?? '',
    restart_required: false,
    on_change: 'none',
    overridden: setting.overridden,
    takes_effect_immediately: true,
    secret: setting.secret ?? false,
  }
}

export function visiblePluginSettings(
  items: readonly PluginSettingOut[],
  variant: 'admin' | 'user',
): PluginSettingOut[] {
  if (variant === 'user') return [...items]
  return items.filter((item) => item.key !== PLUGIN_ENABLED_KEY)
}

export function serverSettingValue(item: PluginSettingOut): SettingScalar | null {
  return scalarValue(item.value) ?? scalarValue(item.default)
}

function scalarValue(value: PluginSettingValue): SettingScalar | null {
  if (typeof value === 'boolean' || typeof value === 'string') return value
  if (typeof value === 'number' && Number.isInteger(value)) return value
  return null
}

/** 服务器值没变时保留未保存草稿，避免保存别的行把显隐开关拨回去。 */
export function nextSettingDrafts(
  items: readonly PluginSettingOut[],
  drafts: Readonly<Record<string, SettingScalar | null | undefined>>,
  previousServer: Readonly<Record<string, SettingScalar | null | undefined>>,
): { drafts: Record<string, SettingScalar | null>; server: Record<string, SettingScalar | null> } {
  const server: Record<string, SettingScalar | null> = {}
  const nextDrafts: Record<string, SettingScalar | null> = {}
  for (const item of items) {
    const next = serverSettingValue(item)
    const hasPrevious = Object.prototype.hasOwnProperty.call(previousServer, item.key)
    const prev = previousServer[item.key]
    const draft = drafts[item.key]
    nextDrafts[item.key] =
      !hasPrevious || draft === undefined || draft === prev || next !== prev ? next : draft
    server[item.key] = next
  }
  return { drafts: nextDrafts, server }
}

export function isPluginSettingVisible(
  items: readonly PluginSettingOut[],
  values: Readonly<Record<string, SettingScalar | null>>,
  target: PluginSettingOut,
): boolean {
  if (target.visible_when_key == null) return true
  const controller = items.find((item) => item.key === target.visible_when_key)
  if (controller == null) return false
  const value =
    values[controller.key] ??
    scalarValue(controller.value) ??
    scalarValue(controller.default)
  return value === target.visible_when_equals
}
