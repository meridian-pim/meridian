<script setup lang="ts">
import { computed } from 'vue'
import { useQuery } from '@tanstack/vue-query'

import { useI18n } from 'vue-i18n'
import { fetchMyPluginApiPermissions } from '@/api/meCredentials'
import { queryKeys } from '@/api/queryKeys'
import { apiErrorMessage } from '@/components/admin/errors'
import MyCredentialPanel from '@/components/settings/MyCredentialPanel.vue'

const { t } = useI18n()
const permissionsQuery = useQuery({
  queryKey: queryKeys.meCredentials.pluginApiPermissions,
  queryFn: ({ signal }) => fetchMyPluginApiPermissions(signal),
})
const permissions = computed(() => permissionsQuery.data.value?.items ?? [])
const permissionsError = computed(() =>
  permissionsQuery.isError.value
    ? apiErrorMessage(permissionsQuery.error.value, t('common.error.generic'))
    : '',
)
</script>

<template>
  <section class="flex flex-col gap-6">
    <div>
      <h2 class="text-content text-base font-medium">{{ t('app.settings.credentials.title') }}</h2>
      <p class="text-content-muted mt-1 text-sm">{{ t('app.settings.credentials.description') }}</p>
    </div>
    <MyCredentialPanel kind="dav" />
    <MyCredentialPanel kind="mcp" />
    <MyCredentialPanel kind="widget" />
    <MyCredentialPanel
      kind="pluginApi"
      :permissions="permissions"
      :permissions-loading="permissionsQuery.isPending.value"
      :permissions-error="permissionsError"
    />
  </section>
</template>
