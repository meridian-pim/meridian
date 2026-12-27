<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'

import {
  createExternalSource,
  deleteExternalSource,
  enqueueExternalSync,
  fetchExternalCollections,
  fetchExternalSources,
  patchExternalCollection,
  patchExternalSource,
  testExternalConnection,
  type ExternalSourceOut,
} from '@/api/externalSources'
import { fetchIcsSubscriptions } from '@/api/icsImport'
import { queryKeys } from '@/api/queryKeys'
import { apiErrorMessage } from '@/components/admin/errors'
import { formatDateTime, formatInteger } from '@/components/admin/format'
import SyncRunsPanel from '@/components/admin/SyncRunsPanel.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import RefreshingFrame from '@/components/common/RefreshingFrame.vue'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Switch } from '@/components/ui/switch'
import { confirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'

const { t, locale } = useI18n()
const syncTimes = ['lastSync', 'lastSuccess'] as const
const toasts = useToast()
const queryClient = useQueryClient()
const editorOpen = ref(false)
const editing = ref<ExternalSourceOut | null>(null)
const selectedId = ref<number | null>(null)
const selectedSubscriptionId = ref<number | null>(null)
const testedOk = ref(false)
const fieldError = reactive({ name: '', base_url: '' })
const form = reactive({
  name: '',
  base_url: '',
  username: '',
  password: '',
  sync_interval_seconds: '3600',
  enabled: true,
})

const listQuery = useQuery({
  queryKey: queryKeys.externalSources.all,
  queryFn: ({ signal }) => fetchExternalSources(signal),
})

const subscriptionsQuery = useQuery({
  queryKey: queryKeys.icsSubscriptions.all,
  queryFn: ({ signal }) => fetchIcsSubscriptions(signal),
})
const subscriptions = computed(() => subscriptionsQuery.data.value?.items ?? [])
const selectedSubscription = computed(() =>
  subscriptions.value.find((item) => item.id === selectedSubscriptionId.value),
)

const sources = computed(() => listQuery.data.value?.items ?? [])
const selected = computed(() => sources.value.find((item) => item.id === selectedId.value) ?? null)
const listPending = computed(() => listQuery.isPending.value)
const listError = computed(() => listQuery.isError.value)
const listFetching = computed(() => listQuery.isFetching.value)
const collectionItems = computed(() => collectionsQuery.data.value?.items ?? [])
const collectionsPending = computed(() => collectionsQuery.isPending.value)

const collectionsQuery = useQuery({
  queryKey: computed(() => queryKeys.externalSources.collections(selected.value?.id ?? 0)),
  queryFn: ({ queryKey, signal }) => fetchExternalCollections(queryKey[1], signal),
  enabled: computed(() => selected.value != null),
})

function invalidate(): void {
  void queryClient.invalidateQueries({ queryKey: queryKeys.externalSources.all })
}

function openCreate(): void {
  editing.value = null
  testedOk.value = false
  form.name = ''
  form.base_url = ''
  form.username = ''
  form.password = ''
  form.sync_interval_seconds = '3600'
  form.enabled = true
  fieldError.name = ''
  fieldError.base_url = ''
  editorOpen.value = true
}

function openEdit(row: ExternalSourceOut): void {
  editing.value = row
  fieldError.name = ''
  fieldError.base_url = ''
  form.name = row.name
  form.base_url = row.base_url
  form.username = row.username ?? ''
  form.password = ''
  form.sync_interval_seconds = String(row.sync_interval_seconds)
  form.enabled = row.enabled
  editorOpen.value = true
}

watch(
  () => [form.base_url, form.username, form.password],
  () => {
    testedOk.value = false
  },
  { flush: 'sync' },
)

watch(editorOpen, (open) => {
  if (!open) form.password = ''
})

const testMutation = useMutation({
  mutationFn: () =>
    testExternalConnection({
      base_url: form.base_url.trim(),
      username: form.username.trim() || null,
      password: form.password || null,
    }),
  onSuccess: (result) => {
    if (!editorOpen.value) return
    if (result.ok) {
      testedOk.value = true
      toasts.success(t('app.settings.externalSync.testOk', { n: result.calendars.length }))
      return
    }
    testedOk.value = false
    toasts.error(result.error || t('app.settings.externalSync.testFail'))
  },
  onError: (error) => {
    testedOk.value = false
    toasts.error(apiErrorMessage(error, t('app.settings.externalSync.testFail')))
  },
})

const saveMutation = useMutation({
  mutationFn: async () => {
    const interval = Number(form.sync_interval_seconds)
    if (editing.value) {
      return patchExternalSource(editing.value.id, {
        name: form.name.trim(),
        base_url: form.base_url.trim(),
        username: form.username.trim() || null,
        password: form.password ? form.password : undefined,
        enabled: form.enabled,
        sync_interval_seconds: interval,
      })
    }
    return createExternalSource({
      name: form.name.trim(),
      base_url: form.base_url.trim(),
      username: form.username.trim() || null,
      password: form.password || null,
      sync_interval_seconds: interval,
    })
  },
  onSuccess: () => {
    toasts.success(
      editing.value ? t('app.settings.externalSync.saved') : t('app.settings.externalSync.created'),
    )
    editorOpen.value = false
    invalidate()
  },
  onError: (error) => toasts.error(apiErrorMessage(error, t('common.error.generic'))),
})

const saving = computed(() => saveMutation.isPending.value)
const testing = computed(() => testMutation.isPending.value)

function submit(): void {
  fieldError.name = ''
  fieldError.base_url = ''
  if (!form.name.trim()) {
    fieldError.name = t('app.settings.externalSync.nameRequired')
    return
  }
  if (!form.base_url.trim()) {
    fieldError.base_url = t('app.settings.externalSync.urlRequired')
    return
  }
  if (!editing.value && !testedOk.value) {
    toasts.error(t('app.settings.externalSync.testFirst'))
    return
  }
  const interval = Number(form.sync_interval_seconds)
  if (!Number.isInteger(interval) || interval < 1 || interval > 2147483647) {
    toasts.error(t('app.settings.externalSync.intervalInvalid'))
    return
  }
  saveMutation.mutate()
}

async function onSync(row: ExternalSourceOut): Promise<void> {
  try {
    await enqueueExternalSync(row.id)
    toasts.success(t('app.settings.externalSync.synced'))
    invalidate()
  } catch (error) {
    toasts.error(apiErrorMessage(error, t('common.error.generic')))
  }
}

async function onToggle(row: ExternalSourceOut): Promise<void> {
  try {
    await patchExternalSource(row.id, { enabled: !row.enabled })
    invalidate()
  } catch (error) {
    toasts.error(apiErrorMessage(error, t('common.error.generic')))
  }
}

async function onDelete(row: ExternalSourceOut): Promise<void> {
  const ok = await confirm({
    title: t('app.settings.externalSync.deleteTitle', { name: row.name }),
    description: t('app.settings.externalSync.deleteBody'),
    confirmLabel: t('common.action.delete'),
    destructive: true,
  })
  if (!ok) return
  try {
    await deleteExternalSource(row.id)
    if (selectedId.value === row.id) selectedId.value = null
    toasts.success(t('app.settings.externalSync.deleted'))
    invalidate()
  } catch (error) {
    toasts.error(apiErrorMessage(error, t('common.error.generic')))
  }
}

async function onToggleCollection(id: number, enabled: boolean): Promise<void> {
  const sourceId = selected.value?.id
  if (sourceId == null) return
  try {
    await patchExternalCollection(sourceId, id, enabled)
    void queryClient.invalidateQueries({
      queryKey: queryKeys.externalSources.collections(sourceId),
    })
  } catch (error) {
    toasts.error(apiErrorMessage(error, t('common.error.generic')))
  }
}
</script>

<template>
  <div class="flex min-w-0 flex-col gap-6">
    <header class="flex flex-wrap items-center justify-between gap-3">
      <h2 class="text-content text-base font-medium">
        {{ t('app.settings.section.external-sync') }}
      </h2>
      <div class="flex flex-wrap gap-2">
        <Button as-child variant="outline" size="sm">
          <RouterLink :to="{ name: 'app-calendars', hash: '#ics-subscriptions-title' }">
            {{ t('app.settings.externalSync.ics') }}
          </RouterLink>
        </Button>
        <Button type="button" size="sm" @click="openCreate">{{
          t('app.settings.externalSync.addSource')
        }}</Button>
      </div>
      <p class="text-content-muted w-full text-sm">{{ t('app.settings.externalSync.hint') }}</p>
    </header>
    <ErrorState
      v-if="listError"
      :message="apiErrorMessage(listQuery.error.value, t('common.error.generic'))"
      @retry="listQuery.refetch()"
    />
    <RefreshingFrame v-else :refreshing="listFetching && !listPending">
      <p v-if="listPending" class="text-content-muted text-sm">{{ t('common.loading') }}</p>
      <p v-else-if="!sources.length" class="text-content-muted text-sm">
        {{ t('app.settings.externalSync.empty') }}
      </p>
      <ul v-else class="grid min-w-0 grid-cols-1 gap-3">
        <li
          v-for="row in sources"
          :key="row.id"
          class="border-border-subtle min-w-0 rounded-lg border p-4"
        >
          <div class="flex flex-wrap items-center justify-between gap-2">
            <h3 class="text-content text-sm font-medium wrap-anywhere">{{ row.name }}</h3>
            <span class="text-content-muted text-xs">{{
              row.stopped
                ? t('app.settings.externalSync.stopped')
                : row.enabled
                  ? t('app.settings.externalSync.enabled')
                  : t('app.settings.externalSync.disabled')
            }}</span>
          </div>
          <p class="text-content-muted mt-1 text-sm wrap-anywhere">{{ row.base_url }}</p>
          <dl class="mt-3 flex flex-wrap gap-x-5 gap-y-2 text-xs">
            <div v-for="field in syncTimes" :key="field">
              <dt class="text-content-muted">{{ t(`app.settings.externalSync.${field}`) }}</dt>
              <dd class="tabular-nums">
                {{
                  formatDateTime(
                    field === 'lastSync' ? row.last_sync_at : row.last_success_at,
                    locale,
                  )
                }}
              </dd>
            </div>
            <div>
              <dt class="text-content-muted">{{ t('app.settings.externalSync.failures') }}</dt>
              <dd>{{ formatInteger(row.consecutive_failures, locale) }}</dd>
            </div>
          </dl>
          <p v-if="row.last_error" class="text-danger mt-2 text-sm wrap-anywhere">
            {{ row.last_error }}
          </p>
          <div class="mt-3 flex flex-wrap gap-2">
            <Button
              size="sm"
              variant="outline"
              :aria-expanded="selectedId === row.id"
              @click="selectedId = selectedId === row.id ? null : row.id"
            >
              {{ t('app.settings.externalSync.details') }}
            </Button>
            <Button size="sm" variant="outline" @click="onSync(row)">{{
              t('app.settings.externalSync.syncNow')
            }}</Button>
            <Button size="sm" variant="ghost" @click="openEdit(row)">{{
              t('common.action.edit')
            }}</Button>
            <Button size="sm" variant="ghost" @click="onToggle(row)">{{
              row.enabled
                ? t('app.settings.externalSync.disable')
                : t('app.settings.externalSync.enable')
            }}</Button>
            <Button size="sm" variant="ghost" class="text-danger" @click="onDelete(row)">{{
              t('common.action.delete')
            }}</Button>
          </div>
          <div
            v-if="selected && selected.id === row.id"
            class="border-border-subtle mt-4 grid min-w-0 gap-4 border-t pt-4"
          >
            <section>
              <h3 class="text-content text-sm font-medium">
                {{ t('app.settings.externalSync.collections') }}
              </h3>
              <ErrorState
                v-if="collectionsQuery.isError.value"
                :message="apiErrorMessage(collectionsQuery.error.value, t('common.error.generic'))"
                @retry="collectionsQuery.refetch()"
              />
              <p v-else-if="collectionsPending" class="text-content-muted mt-2 text-sm">
                {{ t('common.loading') }}
              </p>
              <p v-else-if="!collectionItems.length" class="text-content-muted mt-2 text-sm">
                {{ t('app.settings.externalSync.collectionsEmpty') }}
              </p>
              <ul v-else class="mt-2 grid gap-3">
                <li
                  v-for="item in collectionItems"
                  :key="item.id"
                  class="flex items-start justify-between gap-3 text-sm"
                >
                  <div class="min-w-0 wrap-anywhere">
                    <p>{{ item.remote_display_name || item.remote_href }}</p>
                    <p v-if="item.remote_display_name" class="text-content-muted text-xs">
                      {{ item.remote_href }}
                    </p>
                    <p class="text-content-muted text-xs">
                      {{ t('app.settings.externalSync.lastSync') }} ·
                      {{ formatDateTime(item.last_sync_at, locale) }}
                    </p>
                    <p v-if="item.last_error" class="text-danger text-xs">{{ item.last_error }}</p>
                  </div>
                  <Switch
                    :aria-label="item.remote_display_name || item.remote_href"
                    :model-value="item.enabled"
                    @update:model-value="onToggleCollection(item.id, $event === true)"
                  />
                </li>
              </ul>
            </section>
            <SyncRunsPanel :source="selected" />
          </div>
        </li>
      </ul>
    </RefreshingFrame>
    <ErrorState
      v-if="subscriptionsQuery.isError.value"
      :message="apiErrorMessage(subscriptionsQuery.error.value, t('common.error.generic'))"
      @retry="subscriptionsQuery.refetch()"
    />
    <section v-else-if="subscriptions.length" class="grid min-w-0 gap-3">
      <h2 class="text-content text-base font-medium">
        {{ t('app.settings.externalSync.icsHistory') }}
      </h2>
      <div class="flex flex-wrap gap-2">
        <Button
          v-for="item in subscriptions"
          :key="item.id"
          size="sm"
          :variant="selectedSubscriptionId === item.id ? 'default' : 'outline'"
          class="max-w-full"
          :aria-pressed="selectedSubscriptionId === item.id"
          @click="selectedSubscriptionId = selectedSubscriptionId === item.id ? null : item.id"
        >
          <span class="truncate">{{ item.name }}</span>
        </Button>
      </div>
      <SyncRunsPanel v-if="selectedSubscription" :source="selectedSubscription" />
    </section>
    <Dialog v-model:open="editorOpen">
      <DialogContent class="z-overlay sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>
            {{
              editing
                ? t('app.settings.externalSync.editTitle', { name: editing.name })
                : t('app.settings.externalSync.createTitle')
            }}
          </DialogTitle>
          <DialogDescription>{{ t('app.settings.externalSync.hint') }}</DialogDescription>
        </DialogHeader>
        <fieldset :disabled="testing || saving" class="flex min-w-0 flex-col gap-3">
          <div class="flex flex-col gap-1">
            <Label for="sync-name">{{ t('app.settings.externalSync.name') }}</Label>
            <Input id="sync-name" v-model="form.name" :aria-invalid="Boolean(fieldError.name)" />
            <p v-if="fieldError.name" class="text-danger text-xs">{{ fieldError.name }}</p>
          </div>
          <div class="flex flex-col gap-1">
            <Label for="sync-url">{{ t('app.settings.externalSync.baseUrl') }}</Label>
            <Input
              id="sync-url"
              v-model="form.base_url"
              :aria-invalid="Boolean(fieldError.base_url)"
            />
            <p v-if="fieldError.base_url" class="text-danger text-xs">{{ fieldError.base_url }}</p>
          </div>
          <div class="flex flex-col gap-1">
            <Label for="sync-username">{{ t('app.settings.username') }}</Label>
            <Input id="sync-username" v-model="form.username" />
          </div>
          <div class="flex flex-col gap-1">
            <Label for="sync-password">{{ t('app.settings.externalSync.password') }}</Label>
            <Input id="sync-password" v-model="form.password" type="password" />
            <p v-if="editing" class="text-content-muted text-xs">
              {{ t('app.settings.externalSync.passwordKeep') }}
            </p>
          </div>
          <div class="flex flex-col gap-1">
            <Label for="sync-interval">{{ t('app.settings.externalSync.interval') }}</Label>
            <Input
              id="sync-interval"
              v-model="form.sync_interval_seconds"
              type="number"
              min="1"
              max="2147483647"
            />
          </div>
          <p v-if="!editing" class="text-content-muted text-xs">
            {{ t('app.settings.externalSync.enabledOnCreate') }}
          </p>
          <label v-else class="inline-flex items-center gap-2 text-sm">
            <Checkbox
              :model-value="form.enabled"
              @update:model-value="form.enabled = $event === true"
            />
            {{ t('app.settings.externalSync.enabled') }}
          </label>
        </fieldset>
        <DialogFooter>
          <Button
            type="button"
            variant="outline"
            :disabled="testing || saving"
            @click="testMutation.mutate()"
          >
            {{ t('app.settings.externalSync.testConnection') }}
          </Button>
          <Button type="button" :disabled="saving || testing" @click="submit">
            {{ t('common.action.save') }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  </div>
</template>
