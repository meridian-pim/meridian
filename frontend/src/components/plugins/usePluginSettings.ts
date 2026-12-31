import { readOnly } from '@/lib/offlineAccess'
import { computed, toValue, type MaybeRefOrGetter } from 'vue'
import { useI18n } from 'vue-i18n'
import { useMutation, useMutationState, useQuery, useQueryClient } from '@tanstack/vue-query'

import {
  fetchAdminPluginSettings,
  fetchPluginSettings,
  patchAdminPluginEnabled,
  patchAdminPluginSettings,
  patchPluginEnabled,
  patchPluginSettings,
  syncPlugin,
  type PluginListOut,
  type PluginSettingWriteIn,
  type PluginSettingsOut,
  type PluginSummaryOut,
} from '@/api/plugins'
import { ApiError } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import { apiErrorMessage } from '@/components/admin/errors'
import { visiblePluginSettings, type PluginSaveError } from '@/components/plugins/pluginSettings'
import { useToast } from '@/composables/useToast'

type PluginSettingsSave = { id: string; items: PluginSettingWriteIn[] }

const settingsSaveKeys = {
  admin: [...queryKeys.admin.plugins.all, 'save-settings'] as const,
  user: [...queryKeys.plugins.all, 'save-settings'] as const,
}

function usePendingSettingsSaves(variant: keyof typeof settingsSaveKeys) {
  return useMutationState({
    filters: { mutationKey: settingsSaveKeys[variant], exact: true, status: 'pending' },
    select: ({ state }) => (state.variables as PluginSettingsSave).id,
  })
}

function notifyPluginChange(id: string) {
  if (typeof BroadcastChannel === 'undefined') return
  const channel = new BroadcastChannel('meridian-plugin-access')
  channel.postMessage(id)
  channel.close()
}

export function usePluginSettings(
  pluginId: MaybeRefOrGetter<string>,
  variant: 'admin' | 'user',
  available: MaybeRefOrGetter<boolean> = true,
) {
  const { t } = useI18n()
  const toasts = useToast()
  const queryClient = useQueryClient()
  const id = computed(() => toValue(pluginId))

  const settingsKey = (pluginId: string) =>
    variant === 'admin'
      ? queryKeys.admin.plugins.settings(pluginId)
      : queryKeys.plugins.settings(pluginId)

  const query = useQuery({
    queryKey: computed(() => settingsKey(id.value)),
    queryFn: ({ signal }) =>
      variant === 'admin'
        ? fetchAdminPluginSettings(id.value, signal)
        : fetchPluginSettings(id.value, signal),
    enabled: computed(() => id.value.length > 0 && toValue(available)),
  })

  const items = computed(() => visiblePluginSettings(query.data.value?.items ?? [], variant))
  const pendingSaves = usePendingSettingsSaves(variant)
  const saving = computed(() => pendingSaves.value.includes(id.value))

  const mutation = useMutation({
    mutationKey: settingsSaveKeys[variant],
    mutationFn: ({ id, items }: PluginSettingsSave) =>
      variant === 'admin'
        ? patchAdminPluginSettings(id, { items })
        : patchPluginSettings(id, { items }),
    onSuccess: async (data: PluginSettingsOut, { id, items }) => {
      notifyPluginChange(id)
      const queryKey = settingsKey(id)
      await queryClient.cancelQueries({ queryKey, exact: true })
      queryClient.setQueryData(queryKey, data)
      if (variant === 'user' && items.some((field) => field.key.startsWith('sdk_grant_'))) {
        await queryClient.invalidateQueries({ queryKey: queryKeys.plugins.all, exact: true })
      }
      toasts.success(
        variant === 'admin'
          ? t('admin.settings.savedAll', { count: items.length })
          : t('app.settings.plugins.savedAll', { count: items.length }),
      )
    },
  })

  async function onSave(items: PluginSettingWriteIn[]): Promise<boolean | PluginSaveError> {
    if (items.length === 0) return true
    if (saving.value) return false
    try {
      await mutation.mutateAsync({ id: id.value, items })
      return true
    } catch (error) {
      const message = apiErrorMessage(error, t('common.error.generic'))
      if (!(error instanceof ApiError) || error.code !== 'invalid_setting') return { message }
      // 兼容未携带字段名的宿主，只有单字段提交才能无歧义地定位。
      const field = error.detail.field ?? (items.length === 1 ? items[0]?.key : undefined)
      return { message, field: typeof field === 'string' ? field : undefined }
    }
  }

  return {
    query,
    items,
    onSave,
    saving,
  }
}

export function useAdminPluginEnabled() {
  const { t } = useI18n()
  const toasts = useToast()
  const queryClient = useQueryClient()

  const mutation = useMutation({
    mutationFn: ({ id, enabled }: { id: string; enabled: boolean }) =>
      patchAdminPluginEnabled(id, { enabled }),
    onSuccess: (summary) => {
      notifyPluginChange(summary.id)
      queryClient.setQueryData(queryKeys.admin.plugins.all, (old: PluginListOut | undefined) => {
        if (!old) return { items: [summary] }
        const exists = old.items.some((item) => item.id === summary.id)
        return {
          ...old,
          items: exists
            ? old.items.map((item) => (item.id === summary.id ? summary : item))
            : [...old.items, summary],
        }
      })
      void queryClient.invalidateQueries({ queryKey: queryKeys.plugins.all })
      toasts.success(
        summary.enabled ? t('admin.plugins.enabledToast') : t('admin.plugins.disabledToast'),
      )
    },
    onError: (error) => {
      toasts.error(apiErrorMessage(error, t('common.error.generic')))
    },
  })

  function onToggle(plugin: PluginSummaryOut, enabled: boolean): void {
    mutation.mutate({ id: plugin.id, enabled })
  }

  return {
    mutation,
    onToggle,
    togglingId: computed(() => mutation.variables.value?.id ?? null),
  }
}

type UserPluginAction = { id: string; enabled: boolean } | { id: string; sync: true }

export function useUserPluginActions() {
  const { t } = useI18n()
  const toasts = useToast()
  const queryClient = useQueryClient()
  const list = { queryKey: queryKeys.plugins.all, exact: true }
  const mutationKey = [...list.queryKey, 'action']
  const pending = useMutationState({
    filters: { mutationKey, exact: true, status: 'pending' },
    select: ({ state }) => state.variables as UserPluginAction,
  })
  const pendingIds = computed(() => pending.value.map((action) => action.id))
  const pendingSaves = usePendingSettingsSaves('user')

  const mutation = useMutation({
    mutationKey,
    mutationFn: (action: UserPluginAction) =>
      'sync' in action
        ? syncPlugin(action.id)
        : patchPluginEnabled(action.id, { enabled: action.enabled }),
    onSuccess: async (summary, action) => {
      if (!('sync' in action)) notifyPluginChange(summary.id)
      // 窗口重新聚焦可能正从服务端载入旧状态。优先采用变更响应。
      await queryClient.cancelQueries(list)
      queryClient.setQueryData<PluginListOut>(
        list.queryKey,
        (old) =>
          old && { items: old.items.map((item) => (item.id === summary.id ? summary : item)) },
      )
      if ('sync' in action) {
        if (summary.run_state?.error_code) {
          toasts.error(t('app.settings.plugins.syncFailed'))
        } else {
          toasts.success(t('app.settings.plugins.syncDone'))
        }
      } else {
        void queryClient.invalidateQueries({ queryKey: queryKeys.search.all })
        void queryClient.invalidateQueries({
          queryKey: queryKeys.meCredentials.pluginApiPermissions,
        })
        toasts.success(
          t(
            summary.enabled
              ? 'app.settings.plugins.enabledToast'
              : 'app.settings.plugins.disabledToast',
          ),
        )
      }
    },
    onError: (error) => {
      toasts.error(apiErrorMessage(error, t('common.error.generic')))
    },
  })

  function onToggle(plugin: PluginSummaryOut, enabled: boolean): void {
    if (readOnly.value || plugin.enabled === enabled || pendingIds.value.includes(plugin.id)) return
    mutation.mutate({ id: plugin.id, enabled })
  }

  function canSync(plugin: PluginSummaryOut): boolean {
    return (
      !readOnly.value &&
      plugin.can_sync &&
      !plugin.requires_authorization &&
      plugin.enabled &&
      !pendingIds.value.includes(plugin.id) &&
      !pendingSaves.value.includes(plugin.id)
    )
  }

  function onSync(plugin: PluginSummaryOut): void {
    if (canSync(plugin)) mutation.mutate({ id: plugin.id, sync: true })
  }

  return {
    onToggle,
    onSync,
    canSync,
    pendingIds,
    syncingIds: computed(() =>
      pending.value.filter((action) => 'sync' in action).map(({ id }) => id),
    ),
  }
}
