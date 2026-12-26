<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuery } from '@tanstack/vue-query'
import { RouterLink } from 'vue-router'

import { fetchPlugins } from '@/api/plugins'
import { queryKeys } from '@/api/queryKeys'
import { apiErrorMessage } from '@/components/admin/errors'
import PluginSummaryList from '@/components/plugins/PluginSummaryList.vue'
import UserPluginSyncButton from '@/components/plugins/UserPluginSyncButton.vue'
import { useUserPluginActions } from '@/components/plugins/usePluginSettings'
import ErrorState from '@/components/common/ErrorState.vue'

const { t } = useI18n()
const { onToggle, onSync, canSync, pendingIds, syncingIds } = useUserPluginActions()

const listQuery = useQuery({
  queryKey: queryKeys.plugins.all,
  queryFn: ({ signal }) => fetchPlugins(signal),
})

const items = computed(() => listQuery.data.value?.items ?? [])
const pending = computed(() => listQuery.isPending.value)
const listError = computed(() => listQuery.isError.value)
function sectionRoute(section: string): string {
  return section === 'plugins' ? 'app-plugin-settings' : `app-settings-${section}`
}
</script>

<template>
  <section class="mx-auto flex w-full max-w-2xl flex-col gap-6 px-6 py-8">
    <nav class="border-border-subtle flex flex-wrap gap-2 border-b pb-3" aria-label="Settings">
      <RouterLink
        v-for="item in [
          'appearance',
          'today',
          'highlights',
          'account',
          'reminders',
          'sync',
          'plugins',
        ]"
        :key="item"
        :to="{ name: sectionRoute(item) }"
        class="rounded-md px-3 py-1.5 text-sm"
        :class="item === 'plugins' ? 'bg-brand text-brand-contrast' : 'text-content-muted'"
      >
        {{
          t(item === 'sync' ? 'app.settings.section.sync.title' : `app.settings.section.${item}`)
        }}
      </RouterLink>
    </nav>
    <div class="flex flex-wrap items-start justify-between gap-3">
      <h1 class="text-content text-xl font-semibold">{{ t('app.settings.plugins.title') }}</h1>
      <RouterLink
        class="text-content-muted text-sm hover:text-content"
        :to="{ name: 'app-settings-appearance' }"
      >
        {{ t('app.settings.plugins.backToSettings') }}
      </RouterLink>
    </div>
    <p class="text-content-muted text-sm">{{ t('app.settings.plugins.hint') }}</p>
    <ErrorState
      v-if="listError"
      :message="apiErrorMessage(listQuery.error.value, t('common.error.generic'))"
      @retry="listQuery.refetch()"
    />
    <PluginSummaryList
      v-else
      :items="items"
      :pending="pending"
      :pending-ids="pendingIds"
      :enabled-label="t('app.settings.plugins.enabledForMe')"
      show-enabled-toggle
      settings-route-name="app-plugin-settings-detail"
      :empty-description="t('app.settings.plugins.empty')"
      :empty-action-label="t('app.settings.plugins.emptyAction')"
      :empty-action-to="{ name: 'app-settings-appearance' }"
      @toggle-enabled="onToggle"
    >
      <template #actions="{ plugin }">
        <UserPluginSyncButton
          v-if="plugin.can_sync"
          :plugin-name="plugin.name"
          :disabled="!canSync(plugin)"
          :syncing="syncingIds.includes(plugin.id)"
          @sync="onSync(plugin)"
        />
      </template>
    </PluginSummaryList>
  </section>
</template>
