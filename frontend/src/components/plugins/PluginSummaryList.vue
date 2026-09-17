<script setup lang="ts">
import { Puzzle } from '@lucide/vue'
import { useI18n } from 'vue-i18n'
import type { RouteLocationRaw } from 'vue-router'

import type { PluginSummaryOut } from '@/api/plugins'
import EmptyState from '@/components/common/EmptyState.vue'
import ListSkeleton from '@/components/common/ListSkeleton.vue'
import { Badge } from '@/components/ui/badge'
import { Switch } from '@/components/ui/switch'

const props = defineProps<{
  items: readonly PluginSummaryOut[]
  pending?: boolean
  showEnabledToggle?: boolean
  settingsRouteName: string
  emptyDescription: string
  emptyActionLabel: string
  emptyActionTo?: RouteLocationRaw
  togglingId?: string | null
}>()

const emit = defineEmits<{
  emptyAction: []
  toggleEnabled: [plugin: PluginSummaryOut, enabled: boolean]
}>()

const { t } = useI18n()

function originLabel(origin: PluginSummaryOut['origin']): string {
  return origin === 'in-tree' ? t('admin.plugins.origin.inTree') : t('admin.plugins.origin.dir')
}

function settingsTo(plugin: PluginSummaryOut): RouteLocationRaw {
  return { name: props.settingsRouteName, params: { id: plugin.id } }
}
</script>

<template>
  <ListSkeleton v-if="pending" />
  <EmptyState
    v-else-if="items.length === 0"
    :icon="Puzzle"
    :description="emptyDescription"
    :action-label="emptyActionLabel"
    :action-to="emptyActionTo"
    @action="emit('emptyAction')"
  />
  <ul v-else class="divide-border-subtle divide-y" data-testid="plugin-list">
    <li
      v-for="plugin in items"
      :key="plugin.id"
      class="flex flex-wrap items-center gap-3 py-4"
      :data-plugin-id="plugin.id"
    >
      <RouterLink :to="settingsTo(plugin)" class="min-w-0 flex-1">
        <div class="text-content flex flex-wrap items-center gap-2 text-sm font-medium">
          <span>{{ plugin.name }}</span>
          <Badge v-if="plugin.has_user_settings" variant="secondary">
            {{ t('admin.plugins.userSettings') }}
          </Badge>
        </div>
        <p class="text-content-muted mt-1 text-xs">
          {{ plugin.id }} · {{ t('admin.plugins.version', { version: plugin.version }) }} ·
          {{ originLabel(plugin.origin) }}
        </p>
      </RouterLink>
      <label
        v-if="showEnabledToggle"
        class="flex shrink-0 items-center gap-2 text-sm"
        :data-testid="`plugin-enabled-${plugin.id}`"
      >
        <Switch
          :model-value="plugin.enabled"
          :disabled="togglingId === plugin.id"
          @update:model-value="emit('toggleEnabled', plugin, $event === true)"
        />
        <span class="text-content-muted">{{ t('admin.plugins.enabled') }}</span>
      </label>
    </li>
  </ul>
</template>
