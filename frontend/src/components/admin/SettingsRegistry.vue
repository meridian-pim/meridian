<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuery, useQueryClient } from '@tanstack/vue-query'

import {
  fetchAdminSettings,
  patchAdminSettings,
  type AdminSettingOut,
  type AdminSettingWriteIn,
  type AdminSettingsOut,
  type AdminSystemOut,
  type SettingScalar,
} from '@/api/admin'
import { readOnly } from '@/lib/offlineAccess'
import { queryKeys } from '@/api/queryKeys'
import SettingRow from '@/components/admin/SettingRow.vue'
import { apiErrorMessage } from '@/components/admin/errors'
import {
  draftFromSetting,
  groupSettings,
  isSettingOverridden,
  needsApplyPrompt,
  parseSettingDraft,
  restoreDefaultWrite,
  setValueWrite,
} from '@/components/admin/settings'
import ErrorState from '@/components/common/ErrorState.vue'
import ListSkeleton from '@/components/common/ListSkeleton.vue'
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from '@/components/ui/accordion'
import { Button } from '@/components/ui/button'
import { confirm } from '@/composables/useConfirm'
import { useUnsavedGuard } from '@/composables/useUnsavedGuard'
import { useToast } from '@/composables/useToast'

const { t } = useI18n()
const toasts = useToast()
const queryClient = useQueryClient()
const drafts = ref<Record<string, SettingScalar | null>>({})
const serverDrafts = ref<Record<string, SettingScalar | null>>({})
const pendingUnsets = ref(new Set<string>())
const saving = ref(false)

const settingsQuery = useQuery({
  queryKey: queryKeys.admin.settings,
  queryFn: ({ signal }) => fetchAdminSettings(signal),
})

const groups = computed(() => groupSettings(settingsQuery.data.value?.items ?? []))
const settingsPending = computed(() => settingsQuery.isPending.value)
const settingsError = computed(() => settingsQuery.isError.value)
const openGroups = ref<string[]>([])

function settingDraft(setting: AdminSettingOut): SettingScalar | null {
  if (setting.type === 'bool' || setting.type === 'boolean') return setting.value === true
  if (setting.type === 'collection') {
    return typeof setting.value === 'number' && setting.value !== 0 ? setting.value : 0
  }
  return parseSettingDraft(setting, draftFromSetting(setting))
}

function syncDrafts(
  items: readonly AdminSettingOut[],
  forceKeys: ReadonlySet<string> = new Set(),
): void {
  const nextServer: Record<string, SettingScalar | null> = {}
  for (const setting of items) {
    const key = setting.key
    const serverValue = settingDraft(setting)
    const hasPrevious = Object.prototype.hasOwnProperty.call(serverDrafts.value, key)
    const previousServer = serverDrafts.value[key]
    const draft = drafts.value[key]
    if (
      forceKeys.has(key) ||
      !hasPrevious ||
      !Object.prototype.hasOwnProperty.call(drafts.value, key) ||
      draft === previousServer ||
      serverValue !== previousServer
    ) {
      drafts.value[key] = serverValue
    }
    nextServer[key] = serverValue
  }
  for (const key of Object.keys(drafts.value)) {
    if (!Object.prototype.hasOwnProperty.call(nextServer, key)) delete drafts.value[key]
  }
  serverDrafts.value = nextServer
  pendingUnsets.value = new Set(
    [...pendingUnsets.value].filter((key) => Object.prototype.hasOwnProperty.call(nextServer, key)),
  )
}

watch(
  () => settingsQuery.data.value?.items,
  (items) => {
    if (items) syncDrafts(items)
  },
  { immediate: true },
)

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

async function onRestore(setting: AdminSettingOut): Promise<void> {
  const ok = await confirm({
    title: t('admin.settings.restoreTitle', { key: setting.key }),
    description: t('admin.settings.restoreBody'),
    confirmLabel: t('admin.action.restoreDefault'),
    destructive: true,
  })
  if (!ok) return
  if (isSettingOverridden(setting)) {
    pendingUnsets.value.add(setting.key)
    drafts.value[setting.key] = settingDraft({ ...setting, value: setting.default })
    return
  }
  pendingUnsets.value.delete(setting.key)
  drafts.value[setting.key] = serverDrafts.value[setting.key] ?? settingDraft(setting)
}

function settingWithDraft(setting: AdminSettingOut): AdminSettingOut {
  if (pendingUnsets.value.has(setting.key)) return { ...setting, value: setting.default }
  return Object.prototype.hasOwnProperty.call(drafts.value, setting.key)
    ? { ...setting, value: drafts.value[setting.key] ?? null }
    : setting
}

function onDraft(setting: AdminSettingOut, value: SettingScalar | null): void {
  pendingUnsets.value.delete(setting.key)
  drafts.value[setting.key] = value
}

function collectChanges(): AdminSettingWriteIn[] {
  const items: AdminSettingWriteIn[] = []
  for (const setting of settingsQuery.data.value?.items ?? []) {
    if (pendingUnsets.value.has(setting.key)) {
      items.push(restoreDefaultWrite(setting.key))
      continue
    }
    const value = drafts.value[setting.key]
    if (value !== serverDrafts.value[setting.key]) {
      items.push(setValueWrite(setting.key, value ?? null))
    }
  }
  return items
}

function isDirty(): boolean {
  return collectChanges().length > 0
}

function discard(): void {
  pendingUnsets.value.clear()
  const items = settingsQuery.data.value?.items
  if (items) syncDrafts(items, new Set(items.map((setting) => setting.key)))
}

async function save(): Promise<boolean> {
  if (readOnly.value) return false
  const items = collectChanges()
  if (items.length === 0) return true
  if (saving.value) return false
  saving.value = true
  try {
    const currentSettings = settingsQuery.data.value?.items ?? []
    const applyKeys = items.flatMap((item) => {
      const setting = currentSettings.find((candidate) => candidate.key === item.key)
      return !item.unset && setting && needsApplyPrompt(setting) ? [setting.key] : []
    })
    const apply =
      applyKeys.length > 0
        ? await confirm({
            title: t('admin.settings.applyTitle', { key: applyKeys.join('、') }),
            description: t('admin.settings.applyBody'),
            confirmLabel: t('admin.action.apply'),
          })
        : false
    if (readOnly.value) return false
    const data = await patchAdminSettings({ items, apply })
    writeCache(data)
    pendingUnsets.value.clear()
    syncDrafts(data.items, new Set(items.map((item) => item.key)))
    toasts.success(t('admin.settings.savedBatch', { count: items.length }))
    return true
  } catch (error) {
    toasts.error(apiErrorMessage(error, t('common.error.generic')))
    return false
  } finally {
    saving.value = false
  }
}

useUnsavedGuard({ isDirty, save, discard })
</script>

<template>
  <section>
    <h2 class="sr-only">{{ t('admin.settings.title') }}</h2>
    <ListSkeleton v-if="settingsPending" />
    <ErrorState
      v-else-if="settingsError"
      :message="apiErrorMessage(settingsQuery.error.value, t('common.error.generic'))"
      @retry="settingsQuery.refetch()"
    />
    <template v-else>
      <Accordion class="mt-3" type="multiple" v-model="openGroups">
        <AccordionItem v-for="group in groups" :key="group.group" :value="group.group">
          <AccordionTrigger>{{ group.group }}</AccordionTrigger>
          <AccordionContent>
            <SettingRow
              v-for="setting in group.items"
              :key="setting.key"
              :setting="settingWithDraft(setting)"
              :saving="saving || readOnly"
              :show-save="false"
              :restore-pending="pendingUnsets.has(setting.key)"
              @draft="(value) => onDraft(setting, value)"
              @restore="onRestore(setting)"
            />
          </AccordionContent>
        </AccordionItem>
      </Accordion>
      <div class="mt-4 flex justify-end border-t border-border-subtle pt-4">
        <Button
          type="button"
          data-testid="settings-save-all"
          :disabled="readOnly || saving || !isDirty()"
          @click="save"
        >
          {{ saving ? t('admin.common.saving') : t('common.action.save') }}
        </Button>
      </div>
    </template>
  </section>
</template>
