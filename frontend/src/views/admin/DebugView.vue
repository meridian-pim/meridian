<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuery } from '@tanstack/vue-query'
import { useRouter } from 'vue-router'

import { fetchAdminSettings, isDavDebugEnabled } from '@/api/admin'
import { queryKeys } from '@/api/queryKeys'
import AdminPage from '@/components/admin/AdminPage.vue'
import DavRequestLogPanel from '@/components/admin/DavRequestLogPanel.vue'
import EmptyState from '@/components/common/EmptyState.vue'

const { t } = useI18n()
const router = useRouter()

const settingsQuery = useQuery({
  queryKey: queryKeys.admin.settings,
  queryFn: ({ signal }) => fetchAdminSettings(signal),
})

const settingsEnabled = computed(() => isDavDebugEnabled(settingsQuery.data.value))
/** 设置仍显示开启，但列表已 403：另一边把开关关了。 */
const listDisabled = ref(false)
const enabled = computed(() => settingsEnabled.value && !listDisabled.value)

watch(settingsEnabled, (on) => {
  if (!on) listDisabled.value = false
})
</script>

<template>
  <AdminPage :title="t('admin.debug.title')">
    <div
      v-if="enabled"
      class="bg-warning/15 text-content border-border-subtle rounded-lg border px-4 py-3 text-sm"
      role="status"
    >
      {{ t('admin.debug.enabledBanner') }}
    </div>
    <template v-if="!enabled">
      <h2 class="text-content text-base font-medium">{{ t('admin.debug.disabledTitle') }}</h2>
      <EmptyState
        :description="t('admin.debug.disabledBody')"
        :action-label="t('admin.debug.openSettings')"
        @action="router.push({ name: 'admin-system' })"
      />
      <p class="text-content-muted text-xs">{{ t('admin.debug.disabledHint') }}</p>
    </template>
    <DavRequestLogPanel
      v-else
      :enabled="enabled"
      class="mt-3"
      @debug-off="listDisabled = true"
    />
  </AdminPage>
</template>
