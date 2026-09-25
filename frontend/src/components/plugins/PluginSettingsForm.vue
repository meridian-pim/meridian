<script setup lang="ts">
import type { PluginSettingOut, SettingScalar } from '@/api/plugins'
import SettingRow from '@/components/admin/SettingRow.vue'
import { pluginSettingToRow } from '@/components/plugins/pluginSettings'

defineProps<{
  items: readonly PluginSettingOut[]
  savingKey?: string | null
  emptyDescription: string
}>()

const emit = defineEmits<{
  save: [setting: PluginSettingOut, value: SettingScalar | null]
  restore: [setting: PluginSettingOut]
}>()
</script>

<template>
  <p v-if="items.length === 0" class="text-content-muted text-sm">{{ emptyDescription }}</p>
  <div v-else>
    <SettingRow
      v-for="setting in items"
      :key="setting.key"
      :setting="pluginSettingToRow(setting)"
      :collection-kind="setting.collection_kind ?? null"
      :saving="savingKey === setting.key"
      @save="(value) => emit('save', setting, value)"
      @restore="emit('restore', setting)"
    />
  </div>
</template>
