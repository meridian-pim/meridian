<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuery } from '@tanstack/vue-query'

import { fetchAdminPlugins } from '@/api/plugins'
import { queryKeys } from '@/api/queryKeys'
import AdminPage from '@/components/admin/AdminPage.vue'
import { apiErrorMessage } from '@/components/admin/errors'
import PluginSummaryList from '@/components/plugins/PluginSummaryList.vue'
import { useAdminPluginEnabled } from '@/components/plugins/usePluginSettings'
import ErrorState from '@/components/common/ErrorState.vue'

const { t } = useI18n()
const { onToggle, togglingId } = useAdminPluginEnabled()

const listQuery = useQuery({
  queryKey: queryKeys.admin.plugins.all,
  queryFn: ({ signal }) => fetchAdminPlugins(signal),
})

const items = computed(() => listQuery.data.value?.items ?? [])
const pending = computed(() => listQuery.isPending.value)
const listError = computed(() => listQuery.isError.value)
</script>

<template>
  <AdminPage :title="t('admin.plugins.title')">
    <ErrorState
      v-if="listError"
      :message="apiErrorMessage(listQuery.error.value, t('common.error.generic'))"
      @retry="listQuery.refetch()"
    />
    <PluginSummaryList
      v-else
      :items="items"
      :pending="pending"
      paginated
      show-enabled-toggle
      settings-route-name="admin-plugin-settings"
      :empty-description="t('admin.plugins.empty')"
      :empty-action-label="t('admin.common.emptyRefresh')"
      :toggling-id="togglingId"
      @empty-action="listQuery.refetch()"
      @toggle-enabled="onToggle"
    />
  </AdminPage>
</template>
