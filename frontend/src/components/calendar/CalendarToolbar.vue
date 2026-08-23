<script setup lang="ts">
import { ChevronLeft, ChevronRight } from '@lucide/vue'
import { computed } from 'vue'

import { Button } from '@/components/ui/button'
import { Switch } from '@/components/ui/switch'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import type { CalendarToolbarController, CalendarToolbarLabels, CalendarViewName } from './types'
import { DEFAULT_CALENDAR_TOOLBAR_LABELS } from './types'
import { fromFcView } from './views'

const props = withDefaults(
  defineProps<{
    controller?: CalendarToolbarController | null
    view?: CalendarViewName
    labels?: CalendarToolbarLabels
    showTasks?: boolean
    showTasksLabel?: string
  }>(),
  {
    labels: () => ({ ...DEFAULT_CALENDAR_TOOLBAR_LABELS }),
  },
)

const emit = defineEmits<{
  'change-view': [view: CalendarViewName]
  today: []
  prev: []
  next: []
  'update:showTasks': [show: boolean]
}>()

const title = computed(() => props.controller?.view?.title ?? '')
const view = computed(
  () => props.view ?? fromFcView(props.controller?.view?.type ?? 'timeGridWeek'),
)
const buttons = computed(() => props.controller?.getButtonState() ?? {})

function onViewChange(value: unknown): void {
  const next = Array.isArray(value) ? value[0] : value
  if (next == null || next === '') return
  if (next === 'month' || next === 'week' || next === 'day' || next === 'agenda') {
    emit('change-view', next)
  }
}
</script>

<template>
  <div class="flex min-w-0 flex-1 flex-wrap items-center gap-2" data-testid="calendar-toolbar">
    <div class="flex shrink-0 items-center gap-1">
      <Button
        type="button"
        variant="outline"
        size="icon-sm"
        :aria-label="labels.prev"
        :disabled="buttons.prev?.isDisabled"
        @click="emit('prev')"
      >
        <ChevronLeft />
      </Button>
      <Button
        type="button"
        variant="outline"
        size="sm"
        :disabled="buttons.today?.isDisabled"
        @click="emit('today')"
      >
        {{ labels.today }}
      </Button>
      <Button
        type="button"
        variant="outline"
        size="icon-sm"
        :aria-label="labels.next"
        :disabled="buttons.next?.isDisabled"
        @click="emit('next')"
      >
        <ChevronRight />
      </Button>
    </div>

    <h2
      class="text-content min-w-0 flex-1 basis-full break-words text-sm font-medium whitespace-normal sm:basis-0"
    >
      {{ title }}
    </h2>

    <ToggleGroup
      type="single"
      variant="outline"
      size="sm"
      class="shrink-0"
      :model-value="view"
      :aria-label="labels.views"
      @update:model-value="onViewChange"
    >
      <ToggleGroupItem value="month">{{ labels.month }}</ToggleGroupItem>
      <ToggleGroupItem value="week">{{ labels.week }}</ToggleGroupItem>
      <ToggleGroupItem value="day">{{ labels.day }}</ToggleGroupItem>
      <ToggleGroupItem value="agenda">{{ labels.agenda }}</ToggleGroupItem>
    </ToggleGroup>
    <label
      v-if="showTasksLabel"
      class="flex shrink-0 items-center gap-2 text-sm"
      data-testid="calendar-show-tasks"
    >
      <Switch
        :model-value="showTasks"
        @update:model-value="emit('update:showTasks', $event === true)"
      />
      {{ showTasksLabel }}
    </label>
  </div>
</template>
