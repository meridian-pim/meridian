<script setup lang="ts">
import { ChevronLeft, ChevronRight, ZoomIn, ZoomOut } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import NaturalDateInput from '@/components/form/NaturalDateInput.vue'
import { Button } from '@/components/ui/button'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import type { CalendarToolbarController, CalendarToolbarLabels, CalendarViewName } from './types'
import { DEFAULT_CALENDAR_TOOLBAR_LABELS } from './types'
import { weekOfMonth } from './date'
import { fromFcView } from './views'

const props = withDefaults(
  defineProps<{
    controller?: CalendarToolbarController | null
    view?: CalendarViewName
    date?: string
    weekStart?: number
    labels?: CalendarToolbarLabels
    showZoom?: boolean
    canZoomIn?: boolean
    canZoomOut?: boolean
  }>(),
  {
    weekStart: 1,
    labels: () => ({ ...DEFAULT_CALENDAR_TOOLBAR_LABELS }),
    showZoom: false,
    canZoomIn: false,
    canZoomOut: false,
  },
)

const emit = defineEmits<{
  'change-view': [view: CalendarViewName]
  'update:date': [date: string]
  today: []
  prev: []
  next: []
  'zoom-in': []
  'zoom-out': []
}>()

const { t, locale } = useI18n()
const pickerOpen = ref(false)
const pickerDate = ref<string | null>(null)

const view = computed(
  () => props.view ?? fromFcView(props.controller?.view?.type ?? 'timeGridWeek'),
)

const title = computed(() => {
  if (view.value === 'week' && props.date) {
    const { year, month, week } = weekOfMonth(props.date, props.weekStart)
    const monthLabel = locale.value.startsWith('zh')
      ? String(month)
      : new Intl.DateTimeFormat(locale.value, {
          month: 'long',
          timeZone: 'UTC',
        }).format(new Date(Date.UTC(year, month - 1, 1)))
    return t('app.calendar.weekTitle', { year, month: monthLabel, week })
  }
  return props.controller?.view?.title ?? ''
})

const buttons = computed(() => props.controller?.getButtonState() ?? {})

watch(pickerOpen, (open) => {
  if (open) pickerDate.value = props.date ?? null
})

function onPickerDate(): void {
  const value = pickerDate.value
  if (!value || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return
  emit('update:date', value)
  pickerOpen.value = false
}

function onViewChange(value: unknown): void {
  const next = Array.isArray(value) ? value[0] : value
  if (next == null || next === '') return
  if (next === 'month' || next === 'week' || next === 'day' || next === 'agenda') {
    emit('change-view', next)
  }
}
</script>

<template>
  <div class="flex min-w-0 flex-1 flex-wrap items-center gap-1.5" data-testid="calendar-toolbar">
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

    <Popover v-model:open="pickerOpen">
      <PopoverTrigger as-child>
        <button
          type="button"
          class="text-content hover:text-accent-foreground min-h-8 min-w-0 flex-1 basis-24 wrap-anywhere text-left text-sm font-medium whitespace-normal hover:underline"
          data-testid="calendar-toolbar-title"
          :aria-label="t('app.calendar.jumpToDate')"
        >
          {{ title }}
        </button>
      </PopoverTrigger>
      <PopoverContent class="w-[min(20rem,calc(100vw-1rem))] p-3" align="start">
        <form class="flex flex-col gap-2" @submit.prevent="onPickerDate">
          <NaturalDateInput v-model="pickerDate" />
          <Button type="submit" size="sm" :disabled="!pickerDate">{{
            t('app.calendar.jumpToDate')
          }}</Button>
        </form>
      </PopoverContent>
    </Popover>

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
    <div
      v-if="showZoom"
      class="flex shrink-0 items-center gap-1"
      data-testid="calendar-zoom-controls"
    >
      <Button
        type="button"
        variant="outline"
        size="icon-sm"
        :aria-label="t('app.calendar.zoomOut')"
        :disabled="!canZoomOut"
        data-testid="calendar-zoom-out"
        @click="emit('zoom-out')"
      >
        <ZoomOut />
      </Button>
      <Button
        type="button"
        variant="outline"
        size="icon-sm"
        :aria-label="t('app.calendar.zoomIn')"
        :disabled="!canZoomIn"
        data-testid="calendar-zoom-in"
        @click="emit('zoom-in')"
      >
        <ZoomIn />
      </Button>
    </div>
  </div>
</template>
