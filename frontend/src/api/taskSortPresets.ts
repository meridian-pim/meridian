import { api, type Page } from '@/api/client'
import type { components } from '@/api/generated/schema'

export type TaskSortPresetOut = components['schemas']['TaskSortPresetOut']
export type TaskSortPresetCreateIn = components['schemas']['TaskSortPresetCreateIn']
export type TaskSortPresetPatchIn = components['schemas']['TaskSortPresetPatchIn']

export function fetchTaskSortPresets(signal?: AbortSignal): Promise<Page<TaskSortPresetOut>> {
  return api.get<Page<TaskSortPresetOut>>('/task-sort-presets', { signal })
}

export function createTaskSortPreset(body: TaskSortPresetCreateIn): Promise<TaskSortPresetOut> {
  return api.post<TaskSortPresetOut>('/task-sort-presets', body)
}

export function patchTaskSortPreset(
  id: number,
  body: TaskSortPresetPatchIn,
): Promise<TaskSortPresetOut> {
  return api.patch<TaskSortPresetOut>(`/task-sort-presets/${id}`, body)
}

export function deleteTaskSortPreset(id: number): Promise<void> {
  return api.delete<void>(`/task-sort-presets/${id}`)
}
