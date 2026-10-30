import { computed, toValue, type MaybeRefOrGetter } from 'vue'
import { useI18n } from 'vue-i18n'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'

import {
  fetchAdminPluginSettings,
  fetchPluginSettings,
  patchAdminPluginEnabled,
  patchAdminPluginSettings,
  patchPluginSettings,
  type PluginListOut,
  type PluginSettingOut,
  type PluginSettingValue,
  type PluginSettingsOut,
  type PluginSummaryOut,
} from '@/api/plugins'
import { queryKeys } from '@/api/queryKeys'
import { apiErrorMessage } from '@/components/admin/errors'
import { visiblePluginSettings } from '@/components/plugins/pluginSettings'
import { confirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'

export function usePluginSettings(pluginId: MaybeRefOrGetter<string>, variant: 'admin' | 'user') {
  const { t } = useI18n()
  const toasts = useToast()
  const queryClient = useQueryClient()
  const id = computed(() => toValue(pluginId))

  const queryKey = computed(() =>
    variant === 'admin'
      ? queryKeys.admin.plugins.settings(id.value)
      : queryKeys.plugins.settings(id.value),
  )

  const query = useQuery({
    queryKey,
    queryFn: ({ signal }) =>
      variant === 'admin'
        ? fetchAdminPluginSettings(id.value, signal)
        : fetchPluginSettings(id.value, signal),
    enabled: computed(() => id.value.length > 0),
  })

  const items = computed(() => visiblePluginSettings(query.data.value?.items ?? [], variant))

  function writeCache(data: PluginSettingsOut): void {
    queryClient.setQueryData(queryKey.value, data)
  }

  const mutation = useMutation({
    mutationFn: async (input: { key: string; unset: boolean; value?: PluginSettingValue }) => {
      const item = input.unset
        ? { key: input.key, unset: true }
        : { key: input.key, value: input.value ?? null, unset: false }
      const data =
        variant === 'admin'
          ? await patchAdminPluginSettings(id.value, { items: [item] })
          : await patchPluginSettings(id.value, { items: [item] })
      writeCache(data)
      return data
    },
    onSuccess: (_data, input) => {
      const messageKey =
        variant === 'admin'
          ? input.unset
            ? 'admin.settings.restored'
            : 'admin.settings.saved'
          : input.unset
            ? 'app.settings.plugins.restored'
            : 'app.settings.plugins.saved'
      toasts.success(t(messageKey, { key: input.key }))
    },
    onError: (error) => {
      toasts.error(apiErrorMessage(error, t('common.error.generic')))
    },
  })

  function onSave(setting: PluginSettingOut, value: PluginSettingValue): void {
    mutation.mutate({ key: setting.key, unset: false, value })
  }

  async function onRestore(setting: PluginSettingOut): Promise<void> {
    const titleKey =
      variant === 'admin' ? 'admin.settings.restoreTitle' : 'app.settings.plugins.restoreTitle'
    const bodyKey =
      variant === 'admin' ? 'admin.settings.restoreBody' : 'app.settings.plugins.restoreBody'
    const ok = await confirm({
      title: t(titleKey, { key: setting.key }),
      description: t(bodyKey),
      confirmLabel: t('admin.action.restoreDefault'),
      destructive: true,
    })
    if (ok) mutation.mutate({ key: setting.key, unset: true })
  }

  return {
    query,
    items,
    onSave,
    onRestore,
    saving: computed(() => mutation.isPending.value),
    savingKey: computed(() => mutation.variables.value?.key ?? null),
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
      queryClient.setQueryData(queryKeys.admin.plugins.all, (old: PluginListOut | undefined) => {
        if (!old) return { items: [summary] }
        const exists = old.items.some((item) => item.id === summary.id)
        return {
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
