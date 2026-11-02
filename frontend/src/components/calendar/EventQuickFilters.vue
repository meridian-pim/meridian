<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'
import { ListFilter } from '@lucide/vue'

import { fetchCalendars } from '@/api/collections'
import { queryKeys } from '@/api/queryKeys'
import { fetchTags } from '@/api/tags'
import FilterPopover from '@/components/common/FilterPopover.vue'
import MultiSelectFilter, {
  type MultiSelectOption,
} from '@/components/common/MultiSelectFilter.vue'
import { PRIORITY_BANDS, type PriorityBand } from '@/components/tasks/priority'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'

const props = defineProps<{
  calendarIds: number[]
  tags: string[]
  q: string
  priorities: PriorityBand[]
}>()

const emit = defineEmits<{
  apply: [value: { calendarIds: number[]; tags: string[]; q: string; priorities: PriorityBand[] }]
}>()

const { t } = useI18n()
const open = ref(false)
const draft = ref({
  calendarIds: [...props.calendarIds],
  tags: [...props.tags],
  q: props.q,
  priorities: [...props.priorities],
})

watch(open, (value) => {
  if (value) {
    draft.value = {
      calendarIds: [...props.calendarIds],
      tags: [...props.tags],
      q: props.q,
      priorities: [...props.priorities],
    }
  }
})

const calendarsQuery = useQuery({
  queryKey: queryKeys.collections.calendar,
  queryFn: ({ signal }) => fetchCalendars(signal),
})
const tagsQuery = useQuery({
  queryKey: queryKeys.tags.all,
  queryFn: ({ signal }) => fetchTags(signal),
})
const calendarOptions = computed<MultiSelectOption<number>[]>(() =>
  (calendarsQuery.data.value?.items ?? []).map((item) => ({ value: item.id, label: item.name })),
)
const tagOptions = computed<MultiSelectOption<string>[]>(() =>
  (tagsQuery.data.value?.items ?? []).map((item) => ({
    value: item.name,
    label: `#${item.display_name}`,
    searchText: item.name,
  })),
)
const priorityOptions = computed<MultiSelectOption<PriorityBand>[]>(() =>
  PRIORITY_BANDS.map((value) => ({ value, label: t(`app.tasks.priority.${value}`) })),
)
const hasFilters = computed(
  () =>
    props.calendarIds.length + props.tags.length + props.priorities.length > 0 ||
    props.q.trim() !== '',
)

function apply(): void {
  emit('apply', {
    calendarIds: [...draft.value.calendarIds].sort((a, b) => a - b),
    tags: [...draft.value.tags].sort((a, b) => a.localeCompare(b)),
    q: draft.value.q.trim(),
    priorities: PRIORITY_BANDS.filter((band) => draft.value.priorities.includes(band)),
  })
}

function clear(): void {
  draft.value = { calendarIds: [], tags: [], q: '', priorities: [] }
  apply()
}

function cancel(): void {
  draft.value = {
    calendarIds: [...props.calendarIds],
    tags: [...props.tags],
    q: props.q,
    priorities: [...props.priorities],
  }
}
</script>

<template>
  <div class="flex min-w-0 flex-1 items-center gap-2">
    <slot />
    <FilterPopover
      v-model:open="open"
      :title="t('app.calendar.filter.button')"
      :active="hasFilters"
      can-clear
      @apply="apply"
      @cancel="cancel"
      @clear="clear"
    >
      <template #trigger>
        <Button
          type="button"
          size="icon-sm"
          variant="outline"
          class="relative shrink-0"
          :aria-label="t('app.calendar.filter.button')"
        >
          <ListFilter class="size-4" />
          <span
            v-if="hasFilters"
            class="bg-danger absolute -top-0.5 -right-0.5 size-1.5 rounded-full"
          />
        </Button>
      </template>
      <div class="grid gap-3 pb-3">
        <label class="grid gap-1.5 text-sm">
          <span>{{ t('app.filters.text') }}</span>
          <Input v-model="draft.q" type="search" :placeholder="t('app.calendar.filter.search')" />
        </label>
        <MultiSelectFilter
          v-model="draft.calendarIds"
          :options="calendarOptions"
          :label="t('app.calendar.filter.calendar')"
          :all-label="t('app.calendar.filter.calendarAll')"
          :searchable="true"
        />
        <MultiSelectFilter
          v-model="draft.tags"
          :options="tagOptions"
          :label="t('app.calendar.filter.tag')"
          :all-label="t('app.calendar.filter.tagAll')"
          :searchable="true"
        />
        <MultiSelectFilter
          v-model="draft.priorities"
          :options="priorityOptions"
          :label="t('app.calendar.filter.priority')"
          :all-label="t('app.calendar.filter.priorityAll')"
        />
      </div>
    </FilterPopover>
  </div>
</template>
