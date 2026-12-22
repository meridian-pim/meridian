import { describe, expect, it } from 'vitest'
import { presetPluginScopes } from '../patPermissions'
import type { MePluginApiPermissionOut } from '@/api/meCredentials'

function permission(plugin_id: string, key: string): MePluginApiPermissionOut {
  return { plugin_id, key, scope: `${plugin_id}.${key}`, title: key, description: '' }
}

describe('plugin token shortcut', () => {
  const permissions = [
    permission('school', 'records.read'),
    permission('school', 'records.delete'),
    permission('school', 'manage'),
    permission('other', 'records.read'),
    permission('@host', 'calendar.read'),
    permission('@host', 'calendar.delete'),
    { ...permission('school', 'calendar.read'), scope: 'host:calendar.read' },
  ]

  it('preselects only explicit read permissions of the selected plugin', () => {
    expect(presetPluginScopes(permissions, 'school')).toEqual(['school.records.read'])
  })

  it('never preselects host permissions or permissions without a plugin', () => {
    expect(presetPluginScopes(permissions, '@host')).toEqual([])
    expect(presetPluginScopes(permissions)).toEqual([])
  })
})
