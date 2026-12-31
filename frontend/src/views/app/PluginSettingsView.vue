<script setup lang="ts">
import { readOnly } from '@/lib/offlineAccess'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuery } from '@tanstack/vue-query'
import { onBeforeRouteUpdate, useRoute } from 'vue-router'

import { fetchPlugins } from '@/api/plugins'
import { fetchMyPluginApiPermissions } from '@/api/meCredentials'
import TaskSyncConflicts from '@/components/plugins/TaskSyncConflicts.vue'
import MyCredentialPanel from '@/components/settings/MyCredentialPanel.vue'
import { queryKeys } from '@/api/queryKeys'
import { apiErrorMessage } from '@/components/admin/errors'
import { formatDateTime, formatInteger } from '@/components/admin/format'
import PluginSettingsForm from '@/components/plugins/PluginSettingsForm.vue'
import UserPluginSyncButton from '@/components/plugins/UserPluginSyncButton.vue'
import { usePluginSettings, useUserPluginActions } from '@/components/plugins/usePluginSettings'
import { useUnsavedGuard } from '@/composables/useUnsavedGuard'
import ErrorState from '@/components/common/ErrorState.vue'
import ListSkeleton from '@/components/common/ListSkeleton.vue'
import { Button } from '@/components/ui/button'
import { Switch } from '@/components/ui/switch'

const { t, locale } = useI18n()
const route = useRoute()
const pluginId = computed(() => String(route.params.id ?? ''))
const listQuery = useQuery({
  queryKey: queryKeys.plugins.all,
  queryFn: ({ signal }) => fetchPlugins(signal),
})
const plugin = computed(
  () => listQuery.data.value?.items.find((item) => item.id === pluginId.value) ?? null,
)
const permissionsQuery = useQuery({
  queryKey: queryKeys.meCredentials.pluginApiPermissions,
  queryFn: ({ signal }) => fetchMyPluginApiPermissions(signal),
})
const pluginPermissions = computed(() =>
  (permissionsQuery.data.value?.items ?? []).filter((item) => item.plugin_id === pluginId.value),
)
const hasSettings = computed(() => plugin.value?.has_user_settings === true)
const {
  query: settingsQuery,
  items: settingItems,
  onSave,
  saving,
} = usePluginSettings(pluginId, 'user', hasSettings)
const { onToggle, onSync, canSync, pendingIds, syncingIds } = useUserPluginActions()
const busy = computed(() => pendingIds.value.includes(pluginId.value))
const syncing = computed(() => syncingIds.value.includes(pluginId.value))
const runState = computed(() => plugin.value?.run_state)
const counts = computed(() => Object.entries(runState.value?.counts ?? {}))
const catalogVersion = ref(0)
const hasCatalog = computed(() => settingItems.value.some((i) => i.key === 'sdk_catalog_projects'))
const formRef = ref<{
  isDirty: () => boolean
  save: () => Promise<boolean>
  discard: () => void
} | null>(null)
const dirty = computed(() => formRef.value?.isDirty() ?? false)
const settingsSyncBlocked = computed(() => dirty.value || saving.value)
const { confirmLeave } = useUnsavedGuard({
  isDirty: () => dirty.value,
  save: async () => formRef.value?.save() ?? false,
  discard: () => formRef.value?.discard(),
})
onBeforeRouteUpdate(async (to, from) => (to.params.id === from.params.id ? true : confirmLeave()))

const title = computed(() => plugin.value?.name ?? t('app.settings.plugins.title'))
const listPending = computed(() => listQuery.isPending.value)
const listError = computed(() => listQuery.isError.value)
const missing = computed(() => !listPending.value && !listError.value && plugin.value == null)
const settingsPending = computed(() => hasSettings.value && settingsQuery.isPending.value)
const settingsError = computed(() => hasSettings.value && settingsQuery.isError.value)
const originLabel = computed(() => {
  if (plugin.value == null) return ''
  return plugin.value.origin === 'in-tree'
    ? t('admin.plugins.origin.inTree')
    : t('admin.plugins.origin.dir')
})

function syncSavedSettings(): void {
  if (plugin.value && !settingsSyncBlocked.value) onSync(plugin.value)
}
</script>

<template>
  <section class="mx-auto flex w-full max-w-2xl flex-col gap-6 px-6 py-8">
    <div class="flex flex-wrap items-start justify-between gap-3">
      <h1 class="text-content text-xl font-semibold">{{ title }}</h1>
      <Button as-child size="sm" variant="outline">
        <RouterLink :to="{ name: 'app-plugin-settings' }">
          {{ t('app.settings.plugins.backToList') }}
        </RouterLink>
      </Button>
    </div>

    <ErrorState
      v-if="listError"
      :message="apiErrorMessage(listQuery.error.value, t('common.error.generic'))"
      @retry="listQuery.refetch()"
    />
    <ListSkeleton v-else-if="listPending" />
    <ErrorState
      v-else-if="missing"
      :message="t('app.settings.plugins.notFound')"
      @retry="listQuery.refetch()"
    />
    <div v-else-if="plugin" class="flex flex-col gap-6">
      <p class="text-content-muted text-sm">
        {{ plugin.id }} · {{ t('admin.plugins.version', { version: plugin.version }) }} ·
        {{ originLabel }}
      </p>
      <div class="flex flex-wrap items-center justify-between gap-3">
        <label class="flex items-center gap-2 text-sm">
          <Switch
            :aria-label="`${plugin.name} · ${t(plugin.forced ? 'app.settings.plugins.forced' : 'app.settings.plugins.enabledForMe')}`"
            :model-value="plugin.enabled"
            :disabled="readOnly || busy || plugin.forced"
            @update:model-value="onToggle(plugin, $event === true)"
          />
          {{
            t(plugin.forced ? 'app.settings.plugins.forced' : 'app.settings.plugins.enabledForMe')
          }}
        </label>
        <Button v-if="plugin.enabled && plugin.project_page" as-child size="sm" variant="outline">
          <RouterLink :to="{ name: 'app-project-page', params: { plugin: plugin.id } }">{{
            plugin.project_page
          }}</RouterLink>
        </Button>
        <UserPluginSyncButton
          v-if="plugin.can_sync"
          :plugin-name="plugin.name"
          :disabled="readOnly || !canSync(plugin) || dirty"
          :syncing="syncing"
          :aria-describedby="
            plugin.enabled && settingsSyncBlocked ? 'plugin-sync-save-hint' : undefined
          "
          @sync="syncSavedSettings"
        />
      </div>
      <p v-if="plugin.enabled && plugin.requires_authorization" class="text-content-muted text-sm">
        {{ t('app.settings.plugins.grantHint') }}
      </p>
      <p
        v-if="plugin.can_sync && plugin.enabled && settingsSyncBlocked"
        id="plugin-sync-save-hint"
        class="text-content-muted text-sm"
      >
        {{ t('app.settings.plugins.saveBeforeSync') }}
      </p>
      <section
        v-if="plugin.can_sync || runState"
        class="flex flex-col gap-2 text-sm"
        aria-labelledby="plugin-sync-status"
        aria-live="polite"
      >
        <h2 id="plugin-sync-status" class="text-content font-medium">
          {{ t('app.settings.plugins.syncStatus') }}
        </h2>
        <template v-if="runState">
          <p v-if="runState.error_code" class="text-destructive">
            {{ t('app.settings.plugins.syncErrorCode', { code: runState.error_code }) }}
          </p>
          <dl class="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
            <dt class="text-content-muted">{{ t('app.settings.plugins.lastAttempt') }}</dt>
            <dd>{{ formatDateTime(runState.last_attempt_at, locale) }}</dd>
            <dt class="text-content-muted">{{ t('app.settings.plugins.lastSuccess') }}</dt>
            <dd>{{ formatDateTime(runState.last_success_at, locale) }}</dd>
            <template v-if="counts.length">
              <dt class="text-content-muted">
                {{ t('app.settings.plugins.syncCounts') }}
              </dt>
              <dd>
                <ul class="flex flex-wrap gap-x-3 gap-y-1">
                  <li v-for="[kind, count] in counts" :key="kind">
                    {{
                      t('app.settings.plugins.syncCount', {
                        kind,
                        count: formatInteger(count, locale),
                      })
                    }}
                  </li>
                </ul>
              </dd>
            </template>
          </dl>
        </template>
        <p v-else class="text-content-muted">{{ t('app.settings.plugins.noRuns') }}</p>
      </section>
      <TaskSyncConflicts
        v-if="
          plugin?.enabled &&
          (hasCatalog ||
            (settingItems.some((i) => i.key === 'sdk_tasks_write' && i.value === true) &&
              settingItems.some((i) => i.key === 'sdk_tasks_read' && i.value === true)))
        "
        :key="'tasks-' + pluginId"
        :plugin="pluginId"
        :catalog="hasCatalog"
        :disabled="readOnly || settingsSyncBlocked"
        @changed="catalogVersion++"
      />
      <MyCredentialPanel
        v-if="pluginPermissions.length"
        :key="pluginId"
        kind="pluginApi"
        issue-only
        :permissions="pluginPermissions"
        :preset-plugin-id="pluginId"
      />
      <ErrorState
        v-if="settingsError"
        :message="apiErrorMessage(settingsQuery.error.value, t('common.error.generic'))"
        @retry="settingsQuery.refetch()"
      />
      <ListSkeleton v-else-if="settingsPending" :rows="4" />
      <PluginSettingsForm
        v-else
        :items="hasSettings ? settingItems : []"
        :catalog-plugin="hasCatalog ? (plugin.enabled ? pluginId : '') : undefined"
        :catalog-version="catalogVersion"
        ref="formRef"
        :saving="saving"
        variant="user"
        :save-changes="onSave"
        :empty-description="t('app.settings.plugins.noSettings')"
      />
    </div>
  </section>
</template>
