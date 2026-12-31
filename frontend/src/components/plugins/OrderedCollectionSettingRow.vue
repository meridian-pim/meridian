<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'

import { fetchAddressbooks, fetchCalendars } from '@/api/collections'
import type { PluginSettingOut } from '@/api/plugins'
import { queryKeys } from '@/api/queryKeys'
import CollectionPicker from '@/components/form/CollectionPicker.vue'
import { Button } from '@/components/ui/button'

const props = defineProps<{
  setting: PluginSettingOut
  draftValue?: number[]
  saving?: boolean
  showSave?: boolean
  restorePending?: boolean
}>()

const emit = defineEmits<{
  save: [value: number[]]
  restore: []
  draft: [value: number[]]
}>()
const { t } = useI18n()

const calendars = useQuery({
  queryKey: computed(() =>
    props.setting.collection_kind === 'addressbook'
      ? queryKeys.collections.addressbook
      : queryKeys.collections.calendar,
  ),
  queryFn: ({ signal }) =>
    props.setting.collection_kind === 'addressbook'
      ? fetchAddressbooks(signal)
      : fetchCalendars(signal),
  enabled: computed(() => props.setting.collection_kind != null),
})
const selectedToAdd = ref<number | null>(null)
const draft = ref<number[]>([])
const draggedIndex = ref<number | null>(null)

watch(
  () => [props.setting.value, props.setting.default],
  () => {
    const value = Array.isArray(props.setting.value)
      ? props.setting.value
      : Array.isArray(props.setting.default)
        ? props.setting.default
        : []
    draft.value = value.filter((item): item is number => typeof item === 'number')
  },
  { immediate: true },
)

watch(
  () => props.draftValue,
  (value) => {
    if (value && JSON.stringify(value) !== JSON.stringify(draft.value)) draft.value = [...value]
  },
  { deep: true },
)

watch(draft, (value) => emit('draft', [...value]), { deep: true, immediate: true })

const calendarNames = computed(
  () => new Map((calendars.data.value?.items ?? []).map((item) => [item.id, item.name])),
)
const canAdd = computed(
  () => selectedToAdd.value != null && !draft.value.includes(selectedToAdd.value),
)
const isDirty = computed(
  () => JSON.stringify(draft.value) !== JSON.stringify(props.setting.value ?? []),
)

function addSelected(): void {
  if (!canAdd.value || selectedToAdd.value == null) return
  draft.value = [...draft.value, selectedToAdd.value]
  selectedToAdd.value = null
}

function removeAt(index: number): void {
  draft.value = draft.value.filter((_, itemIndex) => itemIndex !== index)
}

function move(index: number, offset: -1 | 1): void {
  const destination = index + offset
  if (
    index < 0 ||
    index >= draft.value.length ||
    destination < 0 ||
    destination >= draft.value.length
  ) {
    return
  }
  const reordered = [...draft.value]
  const [moved] = reordered.splice(index, 1)
  if (moved == null) return
  reordered.splice(destination, 0, moved)
  draft.value = reordered
}

function onDragStart(event: DragEvent, index: number): void {
  draggedIndex.value = index
  event.dataTransfer?.setData('text/plain', String(index))
  if (event.dataTransfer) event.dataTransfer.effectAllowed = 'move'
}

function onDrop(event: DragEvent, destination: number): void {
  event.preventDefault()
  const sourceText = event.dataTransfer?.getData('text/plain')
  const source = sourceText ? Number.parseInt(sourceText, 10) : draggedIndex.value
  draggedIndex.value = null
  if (source == null || !Number.isInteger(source) || source === destination) return
  if (
    source < 0 ||
    source >= draft.value.length ||
    destination < 0 ||
    destination >= draft.value.length
  ) {
    return
  }
  const reordered = [...draft.value]
  const calendarId = reordered[source]
  if (calendarId == null) return
  reordered.splice(source, 1)
  reordered.splice(destination, 0, calendarId)
  draft.value = reordered
}

function calendarName(id: number): string {
  return calendarNames.value.get(id) ?? `已不可用的日历（${id}）`
}
</script>

<template>
  <section class="border-border-subtle flex flex-col gap-3 border-b py-4 last:border-b-0">
    <div>
      <p class="text-sm font-medium">{{ setting.description }}</p>
      <p class="text-content-muted mt-1 text-xs">拖动调整顺序，也可使用上移和下移按钮。</p>
    </div>

    <div class="flex flex-col gap-2">
      <div
        v-for="(calendarId, index) in draft"
        :key="calendarId"
        class="border-border-subtle bg-surface flex items-center gap-2 rounded-md border p-2"
        :draggable="!saving"
        @dragstart="onDragStart($event, index)"
        @dragover.prevent
        @drop="onDrop($event, index)"
        @dragend="draggedIndex = null"
      >
        <span class="text-content-muted cursor-grab select-none" aria-hidden="true">⠿</span>
        <span class="min-w-0 flex-1 truncate text-sm">
          <span class="text-content-muted mr-2">{{ index + 1 }}.</span
          >{{ calendarName(calendarId) }}
        </span>
        <Button
          type="button"
          size="sm"
          variant="outline"
          :disabled="saving || index === 0"
          :aria-label="`将${calendarName(calendarId)}上移`"
          @click="move(index, -1)"
        >
          上移
        </Button>
        <Button
          type="button"
          size="sm"
          variant="outline"
          :disabled="saving || index === draft.length - 1"
          :aria-label="`将${calendarName(calendarId)}下移`"
          @click="move(index, 1)"
        >
          下移
        </Button>
        <Button
          type="button"
          size="sm"
          variant="ghost"
          :disabled="saving"
          :aria-label="`移除${calendarName(calendarId)}`"
          @click="removeAt(index)"
        >
          移除
        </Button>
      </div>
      <p v-if="draft.length === 0" class="text-content-muted text-sm">尚未选择日历。</p>
    </div>

    <div class="flex flex-wrap items-center gap-2">
      <p v-if="setting.collection_kind == null" class="text-danger text-sm">
        集合列表设置缺少集合类型。
      </p>
      <template v-else>
        <CollectionPicker
          v-model="selectedToAdd"
          :kind="setting.collection_kind"
          mode="filter"
          :collections="
            ['sdk_page_calendars', 'sdk_board_calendars'].includes(setting.key)
              ? (calendars.data.value?.items ?? []).filter((item) => item.source_type === 'local')
              : calendars.data.value?.items
          "
          hide-label
          class="min-w-48 flex-1"
          :disabled="saving"
        />
        <Button type="button" variant="outline" :disabled="saving || !canAdd" @click="addSelected">
          添加到末尾
        </Button>
      </template>
      <Button
        v-if="showSave !== false"
        type="button"
        size="sm"
        :disabled="saving || !isDirty"
        @click="emit('save', [...draft])"
      >
        {{ saving ? '保存中…' : '保存' }}
      </Button>
      <Button
        v-if="setting.overridden"
        type="button"
        size="sm"
        variant="outline"
        :disabled="saving || restorePending"
        @click="emit('restore')"
      >
        {{ restorePending ? t('admin.settings.restorePending') : t('admin.action.restoreDefault') }}
      </Button>
    </div>
  </section>
</template>
