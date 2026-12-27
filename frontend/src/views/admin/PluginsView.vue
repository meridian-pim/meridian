<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import { useMutation, useQuery } from '@tanstack/vue-query'

import { Button } from '@/components/ui/button'
import { confirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'
import { clearPluginConfiguration, fetchAdminPlugins } from '@/api/plugins'
import { queryKeys } from '@/api/queryKeys'
import AdminPage from '@/components/admin/AdminPage.vue'
import { apiErrorMessage } from '@/components/admin/errors'
import PluginSummaryList from '@/components/plugins/PluginSummaryList.vue'
import { useAdminPluginEnabled } from '@/components/plugins/usePluginSettings'
import ErrorState from '@/components/common/ErrorState.vue'

const { t } = useI18n()
const route = useRoute()
const showingRemoved = computed(() => route.query.view === 'removed')
const { onToggle, togglingId } = useAdminPluginEnabled()

const listQuery = useQuery({
  queryKey: queryKeys.admin.plugins.all,
  queryFn: ({ signal }) => fetchAdminPlugins(signal),
})

const toast = useToast()
const cleanup = useMutation({
  mutationFn: (id: string) => clearPluginConfiguration(id),
  onSuccess: async () => {
    toast.success(t('admin.plugins.cleared'))
    await listQuery.refetch()
  },
  onError: (error) => toast.error(apiErrorMessage(error, t('common.error.generic'))),
})
async function clearConfiguration(id: string) {
  if (
    await confirm({
      title: t('admin.plugins.clearTitle', { id }),
      description: t('admin.plugins.clearBody'),
      confirmLabel: t('admin.plugins.clear'),
      destructive: true,
    })
  )
    cleanup.mutate(id)
}

const items = computed(() => listQuery.data.value?.items ?? [])
const pending = computed(() => listQuery.isPending.value)
const listError = computed(() => listQuery.isError.value)
</script>

<template>
  <AdminPage :title="t(showingRemoved ? 'admin.plugins.removed' : 'admin.plugins.title')">
    <template #actions>
      <Button as-child size="sm" variant="outline">
        <RouterLink
          :to="{ name: 'admin-plugins', query: showingRemoved ? {} : { view: 'removed' } }"
        >
          {{ t(showingRemoved ? 'admin.plugins.backToList' : 'admin.plugins.removed') }}
        </RouterLink>
      </Button>
    </template>
    <template v-if="!showingRemoved">
      <p v-for="(reason, id) in listQuery.data.value?.unavailable" :key="id" role="alert">
        {{ t('admin.plugins.unavailable', { id, reason }) }}
      </p>
    </template>
    <section v-if="showingRemoved && !listError && !pending" data-testid="removed-plugins">
      <p v-if="!listQuery.data.value?.removed?.length" class="text-content-muted">
        {{ t('admin.plugins.noRemoved') }}
      </p>
      <ul v-else class="divide-y">
        <li
          v-for="item in listQuery.data.value.removed"
          :key="item.id"
          class="flex flex-wrap items-center justify-between gap-3 py-3"
        >
          <span>{{ item.name }} · {{ item.id }} · {{ item.version }}</span>
          <Button
            variant="destructive"
            size="sm"
            :disabled="cleanup.isPending.value"
            @click="clearConfiguration(item.id)"
          >
            {{ t('admin.plugins.clear') }}
          </Button>
        </li>
      </ul>
    </section>
    <ErrorState
      v-if="listError"
      :message="apiErrorMessage(listQuery.error.value, t('common.error.generic'))"
      @retry="listQuery.refetch()"
    />
    <PluginSummaryList
      v-else-if="!showingRemoved || pending"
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
