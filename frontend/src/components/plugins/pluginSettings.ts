import type { AdminSettingOut } from '@/api/admin'
import type { PluginSettingOut } from '@/api/plugins'

/** 宿主启用旗标，走 PATCH /admin/plugins/{id}，不要当成描述符行。 */
export const PLUGIN_ENABLED_KEY = 'enabled'

export function pluginSettingToRow(setting: PluginSettingOut): AdminSettingOut {
  return {
    key: setting.key,
    group: 'plugin',
    value: setting.value,
    default: setting.default,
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
