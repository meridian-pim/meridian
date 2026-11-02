import { api } from '@/api/client'
import type { components } from '@/api/generated/schema'

export type AutomationRule = components['schemas']['AutomationRuleOut']
export type AutomationRuleInput = components['schemas']['AutomationRuleIn']
export type AutomationCreated = components['schemas']['AutomationCreatedOut']
export type AutomationRun = components['schemas']['AutomationRunOut']
export type AutomationTriggerType = AutomationRule['trigger_type']

export function fetchAutomations(signal?: AbortSignal): Promise<AutomationRule[]> {
  return api.get<AutomationRule[]>('/automations', { signal })
}

export function createAutomation(
  body: AutomationRuleInput,
  signal?: AbortSignal,
): Promise<AutomationCreated> {
  return api.post<AutomationCreated>('/automations', body, { signal })
}

export function updateAutomation(
  id: number,
  body: AutomationRuleInput,
  signal?: AbortSignal,
): Promise<AutomationRule> {
  return api.put<AutomationRule>('/automations/' + id, body, { signal })
}

export function deleteAutomation(id: number, signal?: AbortSignal): Promise<void> {
  return api.delete<void>('/automations/' + id, { signal })
}

export function runAutomation(id: number, signal?: AbortSignal): Promise<{ status: string }> {
  return api.post<{ status: string }>('/automations/' + id + '/run', undefined, { signal })
}

export function fetchAutomationRuns(
  ruleId: number,
  signal?: AbortSignal,
  limit = 20,
): Promise<AutomationRun[]> {
  return api.get<AutomationRun[]>('/automations/runs', {
    query: { rule_id: ruleId, limit },
    signal,
  })
}
