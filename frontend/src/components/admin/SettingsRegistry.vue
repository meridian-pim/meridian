<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'

import {
  fetchAdminSettings,
  patchAdminSettings,
  type AdminSettingOut,
  type AdminSettingsOut,
  type AdminSystemOut,
  type SettingScalar,
} from '@/api/admin'
import { queryKeys } from '@/api/queryKeys'
import SettingRow from '@/components/admin/SettingRow.vue'
import { apiErrorMessage } from '@/components/admin/errors'
import { groupSettings, needsApplyPrompt, restoreDefaultWrite, setValueWrite } from '@/components/admin/settings'
import ErrorState from '@/components/common/ErrorState.vue'
import ListSkeleton from '@/components/common/ListSkeleton.vue'
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from '@/components/ui/accordion'
import { confirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'

const { t } = useI18n()
const toasts = useToast()
const queryClient = useQueryClient()

const settingsQuery = useQuery({
  queryKey: queryKeys.admin.settings,
  queryFn: ({ signal }) => fetchAdminSettings(signal),
})

const groups = computed(() => groupSettings(settingsQuery.data.value?.items ?? []))
const settingsPending = computed(() => settingsQuery.isPending.value)
const settingsError = computed(() => settingsQuery.isError.value)
const openGroups = ref<string[]>([])

watch(
  groups,
  (next) => {
    if (openGroups.value.length === 0) openGroups.value = next.map((group) => group.group)
  },
  { immediate: true },
)

function writeCache(data: AdminSettingsOut): void {
  queryClient.setQueryData(queryKeys.admin.settings, data)
  queryClient.setQueryData(queryKeys.admin.system, (old: AdminSystemOut | undefined) =>
    old ? { ...old, pending_restart: data.pending_restart } : old,
  )
}

const mutation = useMutation({
  mutationFn: async (input: { key: string; setting: AdminSettingOut; unset: boolean; value?: SettingScalar | null }) => {
    const item = input.unset ? restoreDefaultWrite(input.key) : setValueWrite(input.key, input.value ?? null)
    const data = await patchAdminSettings({ items: [item], apply: false })
    writeCache(data)
    if (!input.unset && needsApplyPrompt(input.setting)) {
      const applyNow = await confirm({
        title: t('admin.settings.applyTitle', { key: input.key }),
        description: t('admin.settings.applyBody'),
        confirmLabel: t('admin.action.apply'),
      })
      if (applyNow) {
        const applied = await patchAdminSettings({ items: [item], apply: true })
        writeCache(applied)
      }
    }
    return data
  },
  onSuccess: (_data, input) => {
    toasts.success(
      input.unset
        ? t('admin.settings.restored', { key: input.key })
        : t('admin.settings.saved', { key: input.key }),
    )
  },
  onError: (error) => {
    toasts.error(apiErrorMessage(error, t('common.error.generic')))
  },
})

async function onRestore(setting: AdminSettingOut): Promise<void> {
  const ok = await confirm({
    title: t('admin.settings.restoreTitle', { key: setting.key }),
    description: t('admin.settings.restoreBody'),
    confirmLabel: t('admin.action.restoreDefault'),
    destructive: true,
  })
  if (ok) mutation.mutate({ key: setting.key, setting, unset: true })
}

const saving = computed(() => mutation.isPending.value)
const savingKey = computed(() => mutation.variables.value?.key ?? null)
</script>

<template>
  <section>
    <h2 class="text-content text-base font-medium">{{ t('admin.settings.title') }}</h2>
    <ListSkeleton v-if="settingsPending" />
    <ErrorState
      v-else-if="settingsError"
      :message="apiErrorMessage(settingsQuery.error.value, t('common.error.generic'))"
      @retry="settingsQuery.refetch()"
    />
    <Accordion v-else class="mt-3" type="multiple" v-model="openGroups">
      <AccordionItem v-for="group in groups" :key="group.group" :value="group.group">
        <AccordionTrigger>{{ group.group }}</AccordionTrigger>
        <AccordionContent>
          <SettingRow
            v-for="setting in group.items"
            :key="setting.key"
            :setting="setting"
            :saving="savingKey === setting.key && saving"
            @save="(value) => mutation.mutate({ key: setting.key, setting, unset: false, value })"
            @restore="onRestore(setting)"
          />
        </AccordionContent>
      </AccordionItem>
    </Accordion>
  </section>
</template>
