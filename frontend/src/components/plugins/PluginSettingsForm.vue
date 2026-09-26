<script setup lang="ts">
import { computed, reactive, watch } from 'vue'
import type { PluginSettingOut, SettingScalar } from '@/api/plugins'
import SettingRow from '@/components/admin/SettingRow.vue'
import {
  isPluginSettingVisible,
  nextSettingDrafts,
  pluginSettingToRow,
} from '@/components/plugins/pluginSettings'

const props = defineProps<{
  items: readonly PluginSettingOut[]
  savingKey?: string | null
  emptyDescription: string
}>()

const emit = defineEmits<{
  save: [setting: PluginSettingOut, value: SettingScalar | null]
  restore: [setting: PluginSettingOut]
}>()

const draftValues = reactive<Record<string, SettingScalar | null>>({})
const serverValues = reactive<Record<string, SettingScalar | null>>({})

function resetDrafts(): void {
  const merged = nextSettingDrafts(props.items, draftValues, serverValues)
  for (const key of Object.keys(draftValues)) {
    if (!Object.prototype.hasOwnProperty.call(merged.drafts, key)) delete draftValues[key]
  }
  for (const key of Object.keys(serverValues)) {
    if (!Object.prototype.hasOwnProperty.call(merged.server, key)) delete serverValues[key]
  }
  Object.assign(draftValues, merged.drafts)
  Object.assign(serverValues, merged.server)
}

watch(() => props.items, resetDrafts, { immediate: true })

const visibleItems = computed(() =>
  props.items.filter((item) => isPluginSettingVisible(props.items, draftValues, item)),
)

function onDraft(key: string, value: SettingScalar | null): void {
  draftValues[key] = value
}
</script>

<template>
  <p v-if="visibleItems.length === 0" class="text-content-muted text-sm">{{ emptyDescription }}</p>
  <div v-else>
    <SettingRow
      v-for="setting in visibleItems"
      :key="setting.key"
      :setting="pluginSettingToRow(setting)"
      :collection-kind="setting.collection_kind ?? null"
      :collection-writable-only="setting.collection_writable_only ?? false"
      :saving="savingKey === setting.key"
      @save="(value) => emit('save', setting, value)"
      @restore="emit('restore', setting)"
      @draft="(value) => onDraft(setting.key, value)"
    />
  </div>
</template>
