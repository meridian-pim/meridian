<script setup lang="ts">
import { readOnly } from '@/lib/offlineAccess'
import { computed, h } from 'vue'
import { Puzzle } from '@lucide/vue'
import { useI18n } from 'vue-i18n'
import { RouterLink, type RouteLocationRaw } from 'vue-router'

import type { PluginSummaryOut } from '@/api/plugins'
import DataTable from '@/components/common/DataTable.vue'
import type { DataTableColumnDef } from '@/components/common/dataTable'
import EmptyState from '@/components/common/EmptyState.vue'
import ListSkeleton from '@/components/common/ListSkeleton.vue'
import { Badge } from '@/components/ui/badge'
import { Switch } from '@/components/ui/switch'

const props = defineProps<{
  items: readonly PluginSummaryOut[]
  pending?: boolean
  paginated?: boolean
  showEnabledToggle?: boolean
  settingsRouteName: string
  emptyDescription: string
  emptyActionLabel: string
  emptyActionTo?: RouteLocationRaw
  togglingId?: string | null
  pendingIds?: readonly string[]
  enabledLabel?: string
}>()

const emit = defineEmits<{
  emptyAction: []
  toggleEnabled: [plugin: PluginSummaryOut, enabled: boolean]
}>()

const { t } = useI18n()
const rows = computed(() => [...props.items])

const columns = computed<DataTableColumnDef<PluginSummaryOut>[]>(() => {
  const result: DataTableColumnDef<PluginSummaryOut>[] = [
    {
      accessorKey: 'name',
      header: t('admin.common.name'),
      cell: ({ row }) =>
        h(
          RouterLink,
          {
            to: settingsTo(row.original),
            class: 'text-content font-medium hover:underline',
          },
          () => row.original.name,
        ),
    },
    { accessorKey: 'id', header: t('admin.plugins.id') },
    {
      accessorKey: 'version',
      header: t('admin.plugins.versionLabel'),
      cell: ({ row }) => t('admin.plugins.version', { version: row.original.version }),
    },
    {
      accessorKey: 'origin',
      header: t('admin.common.source'),
      cell: ({ row }) => originLabel(row.original.origin),
    },
    {
      accessorKey: 'has_user_settings',
      header: t('admin.plugins.userSettings'),
      cell: ({ row }) =>
        row.original.has_user_settings ? t('admin.common.yes') : t('admin.common.no'),
    },
  ]
  if (props.showEnabledToggle) {
    result.push({
      accessorKey: 'enabled',
      header: t('admin.plugins.enabled'),
      cell: ({ row }) =>
        h(Switch, {
          modelValue: row.original.enabled,
          disabled: readOnly.value || row.original.forced || props.togglingId === row.original.id,
          'aria-label': `${row.original.name} · ${t('admin.plugins.enabled')}`,
          'onUpdate:modelValue': (enabled: unknown) =>
            emit('toggleEnabled', row.original, enabled === true),
        }),
    })
  }
  return result
})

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
  <DataTable
    v-else-if="paginated"
    :columns="columns"
    :data="rows"
    :get-row-id="(plugin) => plugin.id"
    :empty-description="emptyDescription"
    :empty-action-label="emptyActionLabel"
    @empty-action="emit('emptyAction')"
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
          <Badge v-if="plugin.forced" variant="secondary">{{
            t('app.settings.plugins.forced')
          }}</Badge>
          <Badge v-if="plugin.enabled && plugin.requires_authorization" variant="outline">{{
            t('app.settings.plugins.needsGrant')
          }}</Badge>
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
          :disabled="
            readOnly || plugin.forced || togglingId === plugin.id || pendingIds?.includes(plugin.id)
          "
          :aria-label="`${plugin.name} · ${enabledLabel ?? t('admin.plugins.enabled')}`"
          @update:model-value="emit('toggleEnabled', plugin, $event === true)"
        />
        <span class="text-content-muted">{{ enabledLabel ?? t('admin.plugins.enabled') }}</span>
      </label>
      <slot name="actions" :plugin="plugin" />
    </li>
  </ul>
</template>
