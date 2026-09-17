<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuery } from '@tanstack/vue-query'
import { useRoute } from 'vue-router'

import { fetchAdminPlugins } from '@/api/plugins'
import { queryKeys } from '@/api/queryKeys'
import AdminPage from '@/components/admin/AdminPage.vue'
import { apiErrorMessage } from '@/components/admin/errors'
import PluginSettingsForm from '@/components/plugins/PluginSettingsForm.vue'
import { useAdminPluginEnabled, usePluginSettings } from '@/components/plugins/usePluginSettings'
import ErrorState from '@/components/common/ErrorState.vue'
import ListSkeleton from '@/components/common/ListSkeleton.vue'
import { Button } from '@/components/ui/button'
import { Switch } from '@/components/ui/switch'

const { t } = useI18n()
const route = useRoute()
const pluginId = computed(() => String(route.params.id ?? ''))
const { onToggle, togglingId } = useAdminPluginEnabled()
const {
  query: settingsQuery,
  items: settingItems,
  onSave,
  onRestore,
  savingKey,
} = usePluginSettings(pluginId, 'admin')

const listQuery = useQuery({
  queryKey: queryKeys.admin.plugins.all,
  queryFn: ({ signal }) => fetchAdminPlugins(signal),
})

const plugin = computed(
  () => listQuery.data.value?.items.find((item) => item.id === pluginId.value) ?? null,
)
const title = computed(() => plugin.value?.name ?? t('admin.plugins.title'))
const listPending = computed(() => listQuery.isPending.value)
const listError = computed(() => listQuery.isError.value)
const missing = computed(() => !listPending.value && !listError.value && plugin.value == null)
const settingsPending = computed(() => settingsQuery.isPending.value)
const settingsError = computed(() => settingsQuery.isError.value)
const originLabel = computed(() => {
  if (plugin.value == null) return ''
  return plugin.value.origin === 'in-tree'
    ? t('admin.plugins.origin.inTree')
    : t('admin.plugins.origin.dir')
})
</script>

<template>
  <AdminPage :title="title">
    <template #actions>
      <Button as-child size="sm" variant="outline">
        <RouterLink :to="{ name: 'admin-plugins' }">{{ t('admin.plugins.backToList') }}</RouterLink>
      </Button>
    </template>

    <ErrorState
      v-if="listError"
      :message="apiErrorMessage(listQuery.error.value, t('common.error.generic'))"
      @retry="listQuery.refetch()"
    />
    <ListSkeleton v-else-if="listPending" />
    <ErrorState
      v-else-if="missing"
      :message="t('admin.plugins.notFound')"
      @retry="listQuery.refetch()"
    />
    <div v-else-if="plugin" class="flex flex-col gap-6">
      <section class="flex flex-col gap-3">
        <p class="text-content-muted text-sm">
          {{ plugin.id }} · {{ t('admin.plugins.version', { version: plugin.version }) }} ·
          {{ originLabel }}
        </p>
        <label class="flex items-center gap-2 text-sm" data-testid="plugin-enabled-detail">
          <Switch
            :model-value="plugin.enabled"
            :disabled="togglingId === plugin.id"
            @update:model-value="onToggle(plugin, $event === true)"
          />
          <span>{{ t('admin.plugins.enabled') }}</span>
        </label>
      </section>

      <ErrorState
        v-if="settingsError"
        :message="apiErrorMessage(settingsQuery.error.value, t('common.error.generic'))"
        @retry="settingsQuery.refetch()"
      />
      <ListSkeleton v-else-if="settingsPending" :rows="4" />
      <PluginSettingsForm
        v-else
        :items="settingItems"
        :saving-key="savingKey"
        :empty-description="t('admin.plugins.noSettings')"
        @save="onSave"
        @restore="onRestore"
      />
    </div>
  </AdminPage>
</template>
