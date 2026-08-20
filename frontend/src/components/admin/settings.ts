import type { AdminSettingOut, AdminSettingWriteIn, SettingScalar } from '@/api/admin'

export function isSettingOverridden(setting: AdminSettingOut): boolean {
  if (setting.overridden) return true
  if (setting.secret) return false
  return setting.value !== setting.default
}

export function needsApplyPrompt(setting: Pick<AdminSettingOut, 'on_change'>): boolean {
  return setting.on_change !== 'none'
}

export function restoreDefaultWrite(key: string): AdminSettingWriteIn {
  return { key, unset: true }
}

export function setValueWrite(key: string, value: SettingScalar | null): AdminSettingWriteIn {
  return { key, value, unset: false }
}

export function groupSettings(items: readonly AdminSettingOut[]): Array<{
  group: string
  items: AdminSettingOut[]
}> {
  const map = new Map<string, AdminSettingOut[]>()
  for (const item of items) {
    const list = map.get(item.group) ?? []
    list.push(item)
    map.set(item.group, list)
  }
  return [...map.entries()].map(([group, grouped]) => ({ group, items: grouped }))
}

export function parseSettingDraft(setting: AdminSettingOut, raw: string): SettingScalar | null {
  const trimmed = raw.trim()
  if (setting.type === 'bool' || setting.type === 'boolean') {
    if (trimmed === 'true') return true
    if (trimmed === 'false') return false
  }
  if (setting.type === 'int' || setting.type === 'integer') {
    if (trimmed === '') return null
    const parsed = Number.parseInt(trimmed, 10)
    if (Number.isNaN(parsed)) return null
    return parsed
  }
  return raw
}

export function draftFromSetting(setting: AdminSettingOut): string {
  if (setting.secret || setting.value == null) return ''
  if (typeof setting.value === 'boolean') return setting.value ? 'true' : 'false'
  return String(setting.value)
}
