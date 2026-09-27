<script setup lang="ts">
import { computed } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'

import { fetchCalendars } from '@/api/collections'
import { queryKeys } from '@/api/queryKeys'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  useOverviewPrefsStore,
  type OverviewRangeMode,
  type OverviewSectionPrefs,
} from '@/stores/overviewPrefs'

const { t } = useI18n()
const store = useOverviewPrefsStore()

const calendarsQuery = useQuery({
  queryKey: queryKeys.collections.calendar,
  queryFn: ({ signal }) => fetchCalendars(signal),
})

const calendars = computed(() => calendarsQuery.data.value?.items ?? [])

const ranges: { value: OverviewRangeMode; labelKey: string }[] = [
  { value: 'today', labelKey: 'app.settings.overview.rangeToday' },
  { value: 'near', labelKey: 'app.settings.overview.rangeNear' },
  { value: 'future', labelKey: 'app.settings.overview.rangeFuture' },
]

function patch(
  key: 'events' | 'tasks' | 'highlights',
  patchValue: Partial<OverviewSectionPrefs>,
): void {
  store.patchSection(key, patchValue)
}

function toggleCalendar(
  key: 'events' | 'tasks',
  id: number,
  checked: boolean | 'indeterminate',
): void {
  if (checked === 'indeterminate') return
  const current = store.prefs[key].calendarIds
  const allIds = calendars.value.map((item) => item.id)
  let next: number[]
  if (current.length === 0) {
    // 空 = 全选：取消一项 → 除该项外全部
    next = checked ? [] : allIds.filter((item) => item !== id)
    if (!checked && next.length === 0) next = [-1]
  } else if (current.length === 1 && current[0] === -1) {
    next = checked ? [id] : [-1]
  } else {
    const set = new Set(current.filter((item) => item > 0))
    if (checked) set.add(id)
    else set.delete(id)
    next = [...set].sort((a, b) => a - b)
    if (next.length === 0) next = [-1]
    else if (allIds.length > 0 && next.length === allIds.length) next = []
  }
  patch(key, { calendarIds: next })
}

function calendarChecked(key: 'events' | 'tasks', id: number): boolean {
  const ids = store.prefs[key].calendarIds
  if (ids.length === 0) return true
  if (ids.length === 1 && ids[0] === -1) return false
  return ids.includes(id)
}
</script>

<template>
  <div class="flex flex-col gap-6">
    <div>
      <h2 class="text-content text-base font-medium">{{ t('app.settings.overview.title') }}</h2>
      <p class="text-content-muted mt-2 text-xs">{{ t('app.settings.overview.hint') }}</p>
    </div>

    <section
      v-for="block in [
        { key: 'events' as const, titleKey: 'app.settings.overview.events', calendars: true },
        { key: 'tasks' as const, titleKey: 'app.settings.overview.tasks', calendars: true },
        {
          key: 'highlights' as const,
          titleKey: 'app.settings.overview.highlights',
          calendars: false,
        },
      ]"
      :key="block.key"
      class="border-border-subtle flex flex-col gap-3 rounded-md border p-4"
    >
      <label class="flex items-center gap-2 text-sm font-medium">
        <Checkbox
          :model-value="store.prefs[block.key].enabled"
          @update:model-value="patch(block.key, { enabled: $event === true })"
        />
        {{ t(block.titleKey) }}
      </label>

      <div class="flex flex-wrap gap-2">
        <button
          v-for="item in ranges"
          :key="item.value"
          type="button"
          class="border-border-subtle rounded-md border px-3 py-1.5 text-sm transition-colors"
          :class="
            store.prefs[block.key].range === item.value
              ? 'bg-brand text-brand-contrast border-transparent'
              : 'text-content-muted hover:text-content'
          "
          :disabled="!store.prefs[block.key].enabled"
          @click="patch(block.key, { range: item.value })"
        >
          {{ t(item.labelKey) }}
        </button>
      </div>

      <div
        v-if="store.prefs[block.key].range === 'near'"
        class="flex flex-wrap items-center gap-2"
      >
        <Label :for="`overview-near-${block.key}`" class="text-sm">{{
          t('app.settings.overview.nearDays')
        }}</Label>
        <Input
          :id="`overview-near-${block.key}`"
          type="number"
          min="1"
          max="30"
          class="w-20"
          :model-value="store.prefs[block.key].nearDays"
          :disabled="!store.prefs[block.key].enabled"
          @update:model-value="patch(block.key, { nearDays: Number($event) })"
        />
      </div>

      <label
        v-if="block.key !== 'highlights' && store.prefs[block.key].range !== 'future'"
        class="flex items-center gap-2 text-sm"
      >
        <Checkbox
          :model-value="store.prefs[block.key].includeCompleted"
          :disabled="!store.prefs[block.key].enabled"
          @update:model-value="patch(block.key, { includeCompleted: $event === true })"
        />
        {{ t('app.settings.overview.includeCompleted') }}
      </label>

      <div v-if="block.calendars" class="flex flex-col gap-2">
        <p class="text-content-muted text-xs">{{ t('app.settings.overview.calendars') }}</p>
        <label
          v-for="cal in calendars"
          :key="`${block.key}-${cal.id}`"
          class="flex items-center gap-2 text-sm"
        >
          <Checkbox
            :model-value="calendarChecked(block.key, cal.id)"
            :disabled="!store.prefs[block.key].enabled"
            @update:model-value="toggleCalendar(block.key, cal.id, $event)"
          />
          <span class="truncate">{{ cal.name }}</span>
        </label>
        <p v-if="calendars.length === 0" class="text-content-muted text-xs">
          {{ t('app.settings.overview.noCalendars') }}
        </p>
      </div>
    </section>
  </div>
</template>
