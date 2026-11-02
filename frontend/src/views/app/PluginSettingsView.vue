<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuery } from '@tanstack/vue-query'
import { onBeforeRouteUpdate, useRoute } from 'vue-router'

import { fetchPlugins } from '@/api/plugins'
import { queryKeys } from '@/api/queryKeys'
import { apiErrorMessage } from '@/components/admin/errors'
import PluginSettingsForm from '@/components/plugins/PluginSettingsForm.vue'
import { usePluginSettings } from '@/components/plugins/usePluginSettings'
import { useUnsavedGuard } from '@/composables/useUnsavedGuard'
import ErrorState from '@/components/common/ErrorState.vue'
import ListSkeleton from '@/components/common/ListSkeleton.vue'
import { Button } from '@/components/ui/button'

const { t } = useI18n()
const route = useRoute()
const pluginId = computed(() => String(route.params.id ?? ''))
const {
  query: settingsQuery,
  items: settingItems,
  onSave,
  saving,
} = usePluginSettings(pluginId, 'user')
const formRef = ref<{
  isDirty: () => boolean
  save: () => Promise<boolean>
  discard: () => void
} | null>(null)
const { confirmLeave } = useUnsavedGuard({
  isDirty: () => formRef.value?.isDirty() ?? false,
  save: async () => formRef.value?.save() ?? false,
  discard: () => formRef.value?.discard(),
})
onBeforeRouteUpdate(async (to, from) => (to.params.id === from.params.id ? true : confirmLeave()))

const listQuery = useQuery({
  queryKey: queryKeys.plugins.all,
  queryFn: ({ signal }) => fetchPlugins(signal),
})

const plugin = computed(
  () => listQuery.data.value?.items.find((item) => item.id === pluginId.value) ?? null,
)
const title = computed(() => plugin.value?.name ?? t('app.settings.plugins.title'))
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
      <ErrorState
        v-if="settingsError"
        :message="apiErrorMessage(settingsQuery.error.value, t('common.error.generic'))"
        @retry="settingsQuery.refetch()"
      />
      <ListSkeleton v-else-if="settingsPending" :rows="4" />
      <PluginSettingsForm
        v-else
        :items="settingItems"
        ref="formRef"
        :saving="saving"
        variant="user"
        :save-changes="onSave"
        :empty-description="t('app.settings.plugins.noSettings')"
      />
    </div>
  </section>
</template>
