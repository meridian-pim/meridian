import { api } from '@/api/client'
import type { components } from '@/api/generated/schema'

export type PluginListOut = components['schemas']['PluginListOut']
export type PluginSummaryOut = components['schemas']['PluginSummaryOut']
export type PluginSettingValue = components['schemas']['PluginSettingValue'] | null
export type PluginSettingOut = components['schemas']['PluginSettingOut']
export type PluginSettingsOut = components['schemas']['PluginSettingsOut']
export type PluginEnabledPatchIn = components['schemas']['PluginEnabledPatchIn']
export type PluginSettingWriteIn = components['schemas']['PluginSettingWriteIn']
export type PluginSettingsPatchIn = components['schemas']['PluginSettingsPatchIn']
export type PluginOrigin = components['schemas']['PluginOrigin']
export type SettingScalar = components['schemas']['SettingScalar']

function pluginSegment(pluginId: string): string {
  return encodeURIComponent(pluginId)
}

export function fetchAdminPlugins(signal?: AbortSignal): Promise<PluginListOut> {
  return api.get<PluginListOut>('/admin/plugins', { signal })
}

export function patchAdminPluginEnabled(
  pluginId: string,
  body: PluginEnabledPatchIn,
): Promise<PluginSummaryOut> {
  return api.patch<PluginSummaryOut>(`/admin/plugins/${pluginSegment(pluginId)}`, body)
}

export function clearPluginConfiguration(id: string): Promise<void> {
  return api.delete<void>(`/admin/plugins/${pluginSegment(id)}/configuration`)
}

export function runAdminPlugin(id: string): Promise<Record<string, number>> {
  return api.post<Record<string, number>>(`/admin/plugins/${pluginSegment(id)}/run`)
}

export function fetchAdminPluginSettings(
  pluginId: string,
  signal?: AbortSignal,
): Promise<PluginSettingsOut> {
  return api.get<PluginSettingsOut>(`/admin/plugins/${pluginSegment(pluginId)}/settings`, {
    signal,
  })
}

export function patchAdminPluginSettings(
  pluginId: string,
  body: PluginSettingsPatchIn,
): Promise<PluginSettingsOut> {
  return api.patch<PluginSettingsOut>(`/admin/plugins/${pluginSegment(pluginId)}/settings`, body)
}

export function fetchPlugins(signal?: AbortSignal): Promise<PluginListOut> {
  return api.get<PluginListOut>('/plugins', { signal })
}

export function patchPluginEnabled(
  pluginId: string,
  body: PluginEnabledPatchIn,
): Promise<PluginSummaryOut> {
  return api.patch<PluginSummaryOut>(`/plugins/${pluginSegment(pluginId)}/enabled`, body)
}

export function syncPlugin(pluginId: string): Promise<PluginSummaryOut> {
  return api.post<PluginSummaryOut>(`/plugins/${pluginSegment(pluginId)}/sync`)
}

export function fetchPluginSettings(
  pluginId: string,
  signal?: AbortSignal,
): Promise<PluginSettingsOut> {
  return api.get<PluginSettingsOut>(`/plugins/${pluginSegment(pluginId)}/settings`, { signal })
}

export function patchPluginSettings(
  pluginId: string,
  body: PluginSettingsPatchIn,
): Promise<PluginSettingsOut> {
  return api.patch<PluginSettingsOut>(`/plugins/${pluginSegment(pluginId)}/settings`, body)
}
