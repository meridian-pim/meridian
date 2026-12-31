<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'

import { updateMe } from '@/api/me'
import type { components } from '@/api/generated/schema'
import { errorMessage } from '@/components/settings/formErrors'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { refreshSync, syncStatus } from '@/composables/useLiveInvalidation'
import { useToast } from '@/composables/useToast'
import { readOnly } from '@/lib/offlineAccess'
import { formatYmdInZone } from '@/lib/datetime'
import { offlineState, resetOfflineState } from '@/lib/offlineState'
import { clearOfflineSnapshot, clearOfflineSnapshots } from '@/lib/offlineStore'
import { clearPageCache, enablePageCache, pagesReady } from '@/lib/pageCache'
import { sessionIsCurrent, sessionToken } from '@/lib/sessionGuard'
import { useAuthStore } from '@/stores/auth'

type Settings = Omit<components['schemas']['SyncSettingsUpdate'], 'time_records'> & {
  time_records: components['schemas']['SyncWindow']
}
type WindowKey = 'events' | 'tasks' | 'time_records' | 'event_details' | 'task_details'

const auth = useAuthStore()
const queryClient = useQueryClient()
const { t } = useI18n()
const toasts = useToast()
const busy = ref(false)
const ranges: WindowKey[] = ['events', 'tasks', 'time_records', 'event_details', 'task_details']

function defaults(): Settings {
  return {
    page_cache: false,
    data_cache: false,
    events: { before: 3, after: 5 },
    tasks: { before: 3, after: 5 },
    time_records: { before: 3, after: 5 },
    event_details: { before: 1, after: 2 },
    task_details: { before: 1, after: 2 },
    contact_details: false,
  }
}

const draft = ref<Settings>(defaults())
watch(
  () => auth.user?.sync_settings,
  (settings) => {
    const base = defaults()
    draft.value = settings
      ? {
          ...base,
          ...settings,
          events: { ...base.events, ...settings.events },
          tasks: { ...base.tasks, ...settings.tasks },
          time_records: { ...base.time_records, ...settings.time_records },
          event_details: { ...base.event_details, ...settings.event_details },
          task_details: { ...base.task_details, ...settings.task_details },
        }
      : base
  },
  { immediate: true },
)

const valid = computed(() =>
  ranges.every((key) =>
    ['before', 'after'].every((side) => {
      const value = draft.value[key][side as 'before' | 'after']
      return Number.isInteger(value) && value >= 0 && value <= 365
    }),
  ),
)

const snapshot = computed(() => offlineState.snapshot)
const configured = computed(() => auth.user?.sync_settings?.data_cache)
const failed = ref(false)
const status = computed(() => {
  if (syncStatus.isSyncing || busy.value) return 'downloading'
  if (failed.value || syncStatus.lastError) return 'failed'
  if (
    snapshot.value &&
    pagesReady.value &&
    JSON.stringify(snapshot.value.user.sync_settings) === JSON.stringify(auth.user?.sync_settings)
  )
    return 'ready'
  return 'pending'
})
function rangeLabel(range: { start: string; end: string }) {
  const zone = snapshot.value?.user.default_tzid ?? 'UTC'
  return t('app.settings.section.sync.range', {
    start: formatYmdInZone(new Date(range.start), zone),
    end: formatYmdInZone(new Date(Date.parse(range.end) - 1), zone),
  })
}
function setAccess(value: boolean | 'indeterminate'): void {
  draft.value.page_cache = value === true
  draft.value.data_cache = value === true
}
async function disableLegacyPages(): Promise<void> {
  setAccess(false)
  await save()
}

async function refresh(): Promise<void> {
  failed.value = false
  await refreshSync(queryClient, true)
  if (syncStatus.lastError) toasts.error(syncStatus.lastError)
}

async function save(): Promise<void> {
  if (readOnly.value || !valid.value || busy.value || !auth.user || !sessionIsCurrent()) return
  failed.value = false
  busy.value = true
  const initialUser = auth.user
  const initialSession = sessionToken()
  const isCurrent = () =>
    sessionIsCurrent() && sessionToken() === initialSession && auth.user?.id === initialUser.id
  const submitted = JSON.parse(JSON.stringify(draft.value)) as Settings
  const previous = JSON.stringify(initialUser.sync_settings ?? defaults())
  const pageCacheWasEnabled = initialUser.sync_settings?.page_cache === true
  const settingsUnchanged = () =>
    JSON.stringify(auth.user?.sync_settings ?? defaults()) === previous
  const canCleanAbandonedInstall = () =>
    isCurrent() &&
    !pageCacheWasEnabled &&
    submitted.page_cache &&
    !auth.user?.sync_settings?.page_cache
  let settingsSaved = false
  try {
    if (submitted.page_cache) await enablePageCache()
    if (!isCurrent()) return
    if (!settingsUnchanged()) {
      if (canCleanAbandonedInstall()) await clearPageCache(canCleanAbandonedInstall)
      return
    }
    const session = await updateMe({ sync_settings: submitted })
    settingsSaved = true
    if (!isCurrent() || session.user.id !== initialUser.id || !settingsUnchanged()) return
    auth.applySession(session)
    const appliedUser = auth.user
    const saved = session.user.sync_settings
    if (
      !initialUser.sync_settings?.data_cache ||
      !saved?.data_cache ||
      (initialUser.sync_settings.contact_details && !saved.contact_details)
    ) {
      await clearOfflineSnapshot(session.user.id)
      if (!isCurrent() || auth.user !== appliedUser) return
      resetOfflineState()
    }
    if (!saved?.page_cache) {
      await clearPageCache(
        () => isCurrent() && auth.user === appliedUser && !auth.user?.sync_settings?.page_cache,
      )
    }
    if (!isCurrent() || auth.user !== appliedUser) return
    toasts.success(t('app.settings.section.sync.saved'))
    if (saved?.data_cache) {
      await refreshSync(queryClient, true)
      if (isCurrent() && syncStatus.lastError) toasts.error(syncStatus.lastError)
    }
  } catch (error) {
    if (!isCurrent()) return
    failed.value = true
    if (!settingsSaved && canCleanAbandonedInstall()) {
      await clearPageCache(canCleanAbandonedInstall).catch((cleanupError: unknown) => {
        toasts.error(errorMessage(cleanupError, t('common.error.generic')))
      })
    }
    toasts.error(errorMessage(error, t('common.error.generic')))
  } finally {
    busy.value = false
  }
}

async function clearData(): Promise<void> {
  if (!auth.user || busy.value) return
  busy.value = true
  try {
    await clearOfflineSnapshots()
    resetOfflineState()
    toasts.success(t('app.settings.section.sync.dataCleared'))
  } catch (error) {
    toasts.error(errorMessage(error, t('common.error.generic')))
  } finally {
    busy.value = false
  }
}

async function clearPages(): Promise<void> {
  if (busy.value) return
  busy.value = true
  try {
    await clearPageCache()
    toasts.success(t('app.settings.section.sync.pagesCleared'))
  } catch (error) {
    toasts.error(errorMessage(error, t('common.error.generic')))
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <form class="flex flex-col gap-5" @submit.prevent="save">
    <div class="flex flex-col gap-1">
      <h2 class="text-content text-base font-medium">{{ t('app.settings.section.sync.title') }}</h2>
      <p class="text-content-muted text-sm">{{ t('app.settings.section.sync.hint') }}</p>
    </div>
    <div class="flex flex-wrap items-center gap-2">
      <Checkbox
        id="sync-data-cache"
        :aria-label="t('app.settings.section.sync.dataCache')"
        :model-value="draft.data_cache"
        :disabled="busy || readOnly"
        @update:model-value="setAccess"
      />
      <Label for="sync-data-cache">{{ t('app.settings.section.sync.dataCache') }}</Label>
      <span v-if="configured || busy || failed" role="status" class="text-sm">{{
        t('app.settings.section.sync.' + status)
      }}</span>
      <Button
        v-if="configured"
        type="button"
        size="sm"
        variant="outline"
        :disabled="busy || syncStatus.isSyncing"
        @click="refresh"
        >{{
          status === 'failed' ? t('common.action.retry') : t('app.settings.section.sync.update')
        }}</Button
      >
    </div>
    <p v-if="!configured && auth.user?.sync_settings?.page_cache" class="text-sm">
      {{ t('app.settings.section.sync.legacy') }}
      <Button
        v-if="!draft.data_cache"
        type="button"
        variant="outline"
        size="sm"
        :disabled="busy || readOnly"
        @click="disableLegacyPages"
        >{{ t('app.settings.section.sync.disablePages') }}</Button
      >
    </p>
    <div v-if="snapshot" class="bg-surface-sunken grid gap-1 rounded-md p-3 text-sm">
      <p>
        {{
          t('app.settings.section.sync.updated', {
            time: new Date(snapshot.savedAt).toLocaleString(),
          })
        }}
      </p>
      <p
        v-for="(range, key) in {
          events: snapshot.eventWindow,
          tasks: snapshot.taskWindow,
          time_records: snapshot.timeWindow,
        }"
        :key="key"
        class="flex flex-wrap justify-between gap-x-2"
      >
        <span>{{ t('app.settings.section.sync.ranges.' + key) }}</span
        ><span>{{ rangeLabel(range) }}</span>
      </p>
    </div>
    <fieldset :disabled="busy || readOnly || !draft.data_cache" class="flex flex-col gap-3">
      <legend class="text-sm font-medium">
        {{ t('app.settings.section.sync.downloadRange') }}
      </legend>
      <p class="text-content-muted text-xs">{{ t('app.settings.section.sync.rangeHint') }}</p>
      <div
        class="text-content-muted grid grid-cols-[minmax(0,1fr)_5rem_5rem] gap-2 text-xs"
        aria-hidden="true"
      >
        <span></span><span>{{ t('app.settings.section.sync.before') }}</span
        ><span>{{ t('app.settings.section.sync.after') }}</span>
      </div>
      <div
        v-for="key in ranges"
        :key="key"
        class="grid grid-cols-[minmax(0,1fr)_5rem_5rem] items-center gap-2"
      >
        <span class="text-sm">{{ t(`app.settings.section.sync.ranges.${key}`) }}</span>
        <Label class="sr-only" :for="`sync-${key}-before`">{{
          t('app.settings.section.sync.before')
        }}</Label>
        <Input
          :id="`sync-${key}-before`"
          v-model.number="draft[key].before"
          type="number"
          min="0"
          max="365"
          :aria-label="`${t(`app.settings.section.sync.ranges.${key}`)} ${t('app.settings.section.sync.before')}`"
        />
        <Label class="sr-only" :for="`sync-${key}-after`">{{
          t('app.settings.section.sync.after')
        }}</Label>
        <Input
          :id="`sync-${key}-after`"
          v-model.number="draft[key].after"
          type="number"
          min="0"
          max="365"
          :aria-label="`${t(`app.settings.section.sync.ranges.${key}`)} ${t('app.settings.section.sync.after')}`"
        />
      </div>
      <p class="text-content-muted text-xs">{{ t('app.settings.section.sync.contactsAll') }}</p>
      <div class="flex items-center gap-2">
        <Checkbox
          id="sync-contact-details"
          :aria-label="t('app.settings.section.sync.contactDetails')"
          v-model="draft.contact_details"
        />
        <Label for="sync-contact-details">{{
          t('app.settings.section.sync.contactDetails')
        }}</Label>
      </div>
    </fieldset>
    <p v-if="!valid" class="text-destructive text-xs" role="alert">
      {{ t('app.settings.section.sync.invalidRange') }}
    </p>
    <div class="flex flex-wrap gap-2">
      <Button type="submit" :disabled="busy || readOnly || !valid">{{
        t('app.settings.section.sync.save')
      }}</Button>
      <Button type="button" variant="outline" :disabled="busy" @click="clearData">{{
        t('app.settings.section.sync.clearData')
      }}</Button>
      <Button type="button" variant="outline" :disabled="busy" @click="clearPages">{{
        t('app.settings.section.sync.clearPages')
      }}</Button>
    </div>
  </form>
</template>
