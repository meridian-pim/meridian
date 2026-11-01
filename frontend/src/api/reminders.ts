import { api } from '@/api/client'
import type { components } from '@/api/generated/schema'

/** 服务端注册的提醒提供商及当前用户的全局启用状态。 */
export type ReminderProviderSetting = components['schemas']['ReminderProviderOut']

/** 提醒模板可用变量的名称和说明。 */
export type ReminderVariable = components['schemas']['ReminderVariableOut']

/** 单类提醒的启用状态、模板、变量和投递路由。 */
export type ReminderTypeSetting = components['schemas']['ReminderTypeOut']

/** 当前用户的提醒提供商及类型设置。 */
export type ReminderSettings = components['schemas']['ReminderSettingsOut']

type ReminderSettingsPatch = components['schemas']['ReminderSettingsIn']

/** 读取当前用户的提醒设置和服务端注册项。 */
export function fetchReminderSettings(signal?: AbortSignal): Promise<ReminderSettings> {
  return api.get<ReminderSettings>('/reminders/settings', { signal })
}

/** 保存当前用户可编辑的提醒设置，不提交服务端只读的描述信息。 */
export function patchReminderSettings(settings: ReminderSettings): Promise<ReminderSettings> {
  const body: ReminderSettingsPatch = {
    providers: settings.providers.map(({ id, enabled }) => ({ id, enabled })),
    types: settings.types.map(({ id, enabled, title_template, body_template, provider_ids }) => ({
      id,
      enabled,
      title_template,
      body_template,
      provider_ids,
    })),
  }
  return api.patch<ReminderSettings>('/reminders/settings', body)
}

/** 向当前用户已启用的提醒提供商发送测试提醒。 */
export function sendTestReminder(): Promise<void> {
  return api.post<void>('/reminders/test')
}
