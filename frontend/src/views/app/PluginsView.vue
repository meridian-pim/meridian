<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuery } from '@tanstack/vue-query'

import { fetchPlugins } from '@/api/plugins'
import { queryKeys } from '@/api/queryKeys'
import { apiErrorMessage } from '@/components/admin/errors'
import PluginSummaryList from '@/components/plugins/PluginSummaryList.vue'
import ErrorState from '@/components/common/ErrorState.vue'

const { t } = useI18n()

const listQuery = useQuery({
  queryKey: queryKeys.plugins.all,
  queryFn: ({ signal }) => fetchPlugins(signal),
})

const items = computed(() => listQuery.data.value?.items ?? [])
const pending = computed(() => listQuery.isPending.value)
const listError = computed(() => listQuery.isError.value)
</script>

<template>
  <section class="mx-auto flex w-full max-w-2xl flex-col gap-6 px-6 py-8">
    <div class="flex flex-wrap items-start justify-between gap-3">
      <h1 class="text-content text-xl font-semibold">{{ t('app.settings.plugins.title') }}</h1>
      <RouterLink
        class="text-content-muted text-sm hover:text-content"
        :to="{ name: 'app-settings' }"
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
      settings-route-name="app-plugin-settings-detail"
      :empty-description="t('app.settings.plugins.empty')"
      :empty-action-label="t('app.settings.plugins.emptyAction')"
      :empty-action-to="{ name: 'app-settings' }"
    />
  </section>
</template>
