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
  type PluginSettingWriteIn,
  type PluginSettingsOut,
  type PluginSummaryOut,
} from '@/api/plugins'
import { queryKeys } from '@/api/queryKeys'
import { apiErrorMessage } from '@/components/admin/errors'
import { visiblePluginSettings } from '@/components/plugins/pluginSettings'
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
    mutationFn: async (items: PluginSettingWriteIn[]) => {
      const data =
        variant === 'admin'
          ? await patchAdminPluginSettings(id.value, { items })
          : await patchPluginSettings(id.value, { items })
      writeCache(data)
      return data
    },
    onSuccess: (_data, items) => {
      if (items.length === 0) return
      toasts.success(
        variant === 'admin'
          ? t('admin.settings.savedAll', { count: items.length })
          : t('app.settings.plugins.savedAll', { count: items.length }),
      )
    },
    onError: (error) => {
      toasts.error(apiErrorMessage(error, t('common.error.generic')))
    },
  })

  async function onSave(items: PluginSettingWriteIn[]): Promise<boolean> {
    if (items.length === 0) return true
    try {
      await mutation.mutateAsync(items)
      return true
    } catch {
      return false
    }
  }

  return {
    query,
    items,
    onSave,
    saving: computed(() => mutation.isPending.value),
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
