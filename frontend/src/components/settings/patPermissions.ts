import type { MePluginApiPermissionOut } from '@/api/meCredentials'

/** 快捷签发只预选明确为只读的插件权限，其余权限须本人选择。 */
export function presetPluginScopes(
  permissions: MePluginApiPermissionOut[],
  pluginId?: string,
): string[] {
  if (!pluginId || pluginId === '@host') return []
  return permissions
    .filter(
      (item) =>
        item.plugin_id === pluginId &&
        item.scope === `${pluginId}.${item.key}` &&
        /(?:^|\.)read$/.test(item.key),
    )
    .map((item) => item.scope)
}
