<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { useElementSize, useEventListener, useNow, useScroll } from '@vueuse/core'
import { useI18n } from 'vue-i18n'
import type { TimeRecordOut } from '@/api/time'
import { useTimeDuration } from '@/composables/useTimeDuration'
import { formatCivilDateLabel, formatYmdInZone, dayBoundsIso } from '@/lib/datetime'
import { tagsFromDescription } from '@/lib/timeTags'
import { useAuthStore } from '@/stores/auth'
import { useUiStore } from '@/stores/ui'
import {
  groupDays,
  hour,
  layoutLane,
  recordLink,
  scale,
  trackGeometry,
  type TrackItem,
} from './timeTracks'

const props = defineProps<{
  dayStarts: number[]
  records: TimeRecordOut[]
  plans: TrackItem[]
  selectedId: number | null
  planId?: string
  draft: { started_at: string; ended_at: string | null } | null
  ready: boolean
}>()
const emit = defineEmits<{
  create: [start: string, end: string]
  select: [record: TimeRecordOut]
  plan: [plan: TrackItem]
  context: [record: TimeRecordOut, event: MouseEvent]
}>()
const { t, locale } = useI18n()
const { format } = useTimeDuration()
const auth = useAuthStore()
const zone = computed(() => auth.user?.default_tzid ?? 'UTC')
const now = useNow({ interval: 10000 })
const viewport = ref<HTMLElement>()
const { y } = useScroll(viewport)
const { height, width } = useElementSize(viewport)
const gutter = ref<HTMLElement>()
const { width: gutterWidth } = useElementSize(gutter)
const clock = computed(
  () =>
    new Intl.DateTimeFormat(locale.value, {
      timeZone: zone.value,
      hour: '2-digit',
      minute: '2-digit',
      hourCycle: 'h23',
    }),
)
const actual = computed(() => {
  const rows: TrackItem[] = props.records.map((record) => ({
    id: 'actual:' + record.id,
    start: Date.parse(record.started_at),
    end: record.ended_at
      ? Date.parse(record.ended_at)
      : Math.max(Date.parse(record.started_at), now.value.getTime()),
    record,
    title: record.description || record.linked_summary || '',
    tags: tagsFromDescription(record.description),
    link: recordLink(record),
  }))
  if (props.draft) {
    const start = Date.parse(props.draft.started_at)
    rows.push({
      id: 'draft',
      draft: true,
      start,
      end: props.draft.ended_at ? Date.parse(props.draft.ended_at) : start + hour / 4,
      title: t('app.time.editor.create'),
      tags: [],
    })
  }
  return rows
})
const selectedLink = computed(
  () =>
    props.plans.find((p) => p.id === props.planId)?.link ??
    actual.value.find((a) => a.record?.id === props.selectedId)?.link,
)
function highlighted(item: TrackItem) {
  return (
    item.id === props.planId ||
    item.record?.id === props.selectedId ||
    (!!selectedLink.value && item.link === selectedLink.value)
  )
}
function tone(item: TrackItem) {
  return item.plan ? item.color || 'var(--color-content-muted)' : 'var(--color-brand)'
}
const dateHeight = 34
const plannedDays = computed(() => groupDays(props.dayStarts, props.plans))
const actualDays = computed(() => groupDays(props.dayStarts, actual.value))
const days = computed(() => {
  let offset = 0
  return props.dayStarts.map((start, index) => {
    const date = formatYmdInZone(new Date(start), zone.value)
    const end = props.dayStarts[index + 1] ?? Date.parse(dayBoundsIso(date, zone.value).end)
    const planned = layoutLane(plannedDays.value[index]!, start, end)
    const recorded = layoutLane(actualDays.value[index]!, start, end)
    const size = Math.max(planned.height, recorded.height) + dateHeight
    const day = { date, start, end, index, offset, size, lanes: [planned, recorded] }
    offset += size
    return day
  })
})
const ui = useUiStore()
type DayRange = Pick<(typeof days.value)[number], 'start' | 'end'>
const drag = ref<{
  pointerId: number
  day: DayRange
  origin: number
  current: number
  step: number
}>()

// 位置与刻度都按当天起点后的实际经过时间计算，避免夏令时日和条目撑高的尾部偏移。
const selection = computed(() => {
  const range = drag.value
  if (!range || Math.abs(range.current - range.origin) < 5) return null
  const { day, step } = range
  const limit = Math.min(day.end, Math.floor(now.value.getTime() / 60000) * 60000)
  const snap = (px: number) =>
    Math.min(limit, day.start + Math.max(0, Math.round(px / scale / step)) * step)
  const start = snap(Math.min(range.origin, range.current))
  const end = snap(Math.max(range.origin, range.current))
  if (end <= start) return null
  return { day: day.start, start, end }
})

function beginRange(event: PointerEvent, day: DayRange): void {
  // 触屏保留原生滚动，卡片和轨道继续处理自己的点击与菜单。
  if (event.pointerType === 'touch' || event.button !== 0 || !event.isPrimary || !props.ready)
    return
  const lane = event.currentTarget as HTMLElement
  const origin = event.clientY - lane.getBoundingClientRect().top
  if (origin < 0 || origin / scale >= Math.min(day.end, Date.now()) - day.start) return
  lane.setPointerCapture(event.pointerId)
  drag.value = {
    pointerId: event.pointerId,
    day: { start: day.start, end: day.end },
    origin,
    current: origin,
    step: ui.calendarSnapMinutes * 60000,
  }
}

function moveRange(event: PointerEvent): void {
  if (drag.value?.pointerId !== event.pointerId) return
  drag.value.current =
    event.clientY - (event.currentTarget as HTMLElement).getBoundingClientRect().top
}

function finishRange(event: PointerEvent): void {
  if (drag.value?.pointerId !== event.pointerId) return
  moveRange(event)
  const range = selection.value
  cancelRange()
  if (range) emit('create', new Date(range.start).toISOString(), new Date(range.end).toISOString())
}

function cancelRange(): void {
  drag.value = undefined
}

watch([() => props.dayStarts, () => props.ready], cancelRange)
useEventListener(window, 'blur', cancelRange)
useEventListener(
  window,
  'keydown',
  (event) => {
    if (drag.value && event.key === 'Escape') {
      event.stopPropagation()
      cancelRange()
    }
  },
  { capture: true },
)

const total = computed(() => {
  const last = days.value.at(-1)
  return last ? last.offset + last.size : 0
})
// 滚动只改变可见日期集合时才重新计算路径，轨道宽度变化单独触发。
const visibleDays = computed<typeof days.value>((previous) => {
  const list = days.value.filter(
    (d) => d.offset + d.size >= y.value - 300 && d.offset <= y.value + height.value + 300,
  )
  return previous?.length === list.length && list.every((day, i) => day === previous[i])
    ? previous
    : list
})
const visible = computed(() => {
  // 视口宽度已扣除滚动条，刻度列跟随用户字号。
  const laneWidth = Math.max(0, (width.value - gutterWidth.value) / 2 - 1)
  return visibleDays.value.map((day) => ({
    ...day,
    lanes: day.lanes.map((lane) =>
      lane.blocks.map((b) => ({ ...b, ...trackGeometry(b, laneWidth) })),
    ),
  }))
})
function jump(item?: Pick<TrackItem, 'id'>) {
  const day = days.value.find((d) => d.lanes.some((l) => l.blocks.some((b) => b.id === item?.id)))
  const block = day?.lanes.flatMap((l) => l.blocks).find((b) => b.id === item?.id)
  if (!viewport.value) return
  viewport.value.scrollTop = day && block ? day.offset + Math.max(0, block.label - 96) : 0
  y.value = viewport.value.scrollTop
}
watch(
  () => [props.dayStarts, props.ready] as const,
  async () => {
    if (!props.ready) return
    await nextTick()
    const first = days.value.find((d) => d.lanes.some((l) => l.blocks.length))
    const items = first?.lanes.flatMap((l) => l.blocks).sort((a, b) => a.start - b.start)
    jump(items?.[0]?.source)
  },
  { immediate: true },
)
defineExpose({ jump })

function label(item: TrackItem) {
  return [
    item.title || t('app.time.untitled'),
    item.record?.linked_summary,
    item.plan?.collection_name,
    ...item.tags.map((tag) => '#' + tag),
  ]
    .filter(Boolean)
    .join(' · ')
}
</script>
<template>
  <div class="flex h-full min-h-0 flex-col">
    <div
      class="border-border-subtle grid grid-cols-[3rem_1fr_1fr] border-y text-center text-sm font-semibold"
    >
      <span ref="gutter" />
      <div class="border-border-subtle border-l py-2">{{ t('app.time.planned') }}</div>
      <div class="text-brand border-border-subtle border-l py-2">{{ t('app.time.actual') }}</div>
    </div>
    <div
      ref="viewport"
      class="min-h-0 flex-1 overflow-auto [overflow-anchor:none]"
      data-testid="time-scroll"
      @scroll="cancelRange"
    >
      <div class="relative" :style="{ height: total + 'px' }">
        <section
          v-for="day in visible"
          :key="day.date"
          class="absolute inset-x-0"
          :style="{ top: day.offset + 'px', height: day.size + 'px' }"
        >
          <h3
            class="bg-surface-sunken text-content sticky top-0 z-10 flex items-center justify-between px-3 text-xs font-semibold"
            :style="{ height: dateHeight + 'px' }"
          >
            {{ formatCivilDateLabel(day.date, locale, zone, { weekday: 'short' }) }}
            <span class="text-content-muted font-normal">{{ day.date }}</span>
          </h3>
          <div
            class="relative grid grid-cols-[3rem_minmax(0,1fr)_minmax(0,1fr)]"
            :style="{ height: day.size - dateHeight + 'px' }"
            :data-testid="'time-axis-' + day.index"
          >
            <div>
              <div
                v-for="n in Math.ceil((day.end - day.start) / hour)"
                :key="n"
                class="border-border-subtle text-content-muted absolute inset-x-0 border-t pt-1 pl-1 text-xs tabular-nums"
                :style="{ top: (n - 1) * hour * scale + 'px' }"
              >
                {{ clock.format(day.start + (n - 1) * hour) }}
              </div>
            </div>
            <div
              v-for="(lane, index) in day.lanes"
              :key="index"
              class="border-border-subtle relative border-l"
              :class="{ 'select-none': drag }"
              @pointerdown.self="beginRange($event, day)"
              @pointermove="moveRange"
              @pointerup="finishRange"
              @lostpointercapture="cancelRange"
              @pointercancel="cancelRange"
              :data-testid="index ? 'actual' : 'planned'"
            >
              <div
                v-for="b in lane"
                :key="b.id"
                class="entry"
                :class="{ 'is-active': highlighted(b), 'is-draft': b.draft }"
                :style="{ '--tone': tone(b) }"
                @click="b.record ? emit('select', b.record) : emit('plan', b.source)"
                @contextmenu="
                  b.record && ($event.preventDefault(), emit('context', b.record, $event))
                "
              >
                <svg aria-hidden="true" class="band" :class="{ mirror: !index }">
                  <path :d="b.path" />
                </svg>
                <svg
                  aria-hidden="true"
                  class="rail"
                  :style="{
                    top: b.top + 'px',
                    height: (b.height || 1) + 'px',
                    width: b.width + 'px',
                    [index ? 'left' : 'right']: b.left + 'px',
                  }"
                >
                  <rect
                    class="bar"
                    :data-bar="b.id"
                    width="100%"
                    height="100%"
                    :rx="Math.min(1, b.height / 4)"
                  >
                    <title>{{ label(b) }}</title>
                  </rect>
                </svg>
                <button
                  type="button"
                  class="track-card text-content absolute flex flex-col justify-center overflow-hidden px-1.5 md:px-2 text-left text-sm"
                  :data-testid="b.draft ? 'time-draft' : b.record ? 'time-actual' : 'time-planned'"
                  :data-key="b.id"
                  :title="label(b) + ' · ' + clock.format(b.start) + ' – ' + clock.format(b.end)"
                  :disabled="b.draft"
                  :aria-pressed="highlighted(b)"
                  :style="{
                    top: b.label + 'px',
                    height: b.size + 'px',
                    [index ? 'left' : 'right']: b.card + 'px',
                    [index ? 'right' : 'left']: '4px',
                    borderRadius: index ? '0 6px 6px 0' : '6px 0 0 6px',
                  }"
                >
                  <span class="w-full truncate font-medium"
                    ><span
                      v-if="b.record && !b.record.ended_at"
                      class="bg-brand mr-1 inline-block size-2 rounded-full"
                      data-testid="time-live"
                    /><span v-if="b.columns > 6" class="mr-1 text-xs tabular-nums"
                      >{{ b.column + 1 }}/{{ b.columns }}</span
                    >{{ b.title || t('app.time.untitled') }}</span
                  >
                  <span class="text-content-muted w-full truncate text-xs tabular-nums"
                    >{{ clock.format(b.start) }} –
                    {{
                      b.record && !b.record.ended_at && b.end === b.source.end
                        ? t('app.time.running')
                        : b.end === day.end
                          ? '24:00'
                          : clock.format(b.end)
                    }}<span class="hidden lg:inline"> · {{ format(b.end - b.start) }}</span></span
                  >
                  <span v-if="b.size >= 68" class="text-content-muted w-full truncate text-xs"
                    >{{ b.record?.linked_summary || b.plan?.collection_name }}
                    {{ b.tags.map((tag) => '#' + tag).join(' ') }}</span
                  >
                </button>
              </div>
            </div>
            <div
              v-if="selection && selection.day === day.start"
              class="pointer-events-none absolute right-0 left-1/2 z-[4] bg-brand/20 ring-1 ring-inset ring-brand"
              :style="{
                top: (selection.start - day.start) * scale + 'px',
                height: (selection.end - selection.start) * scale + 'px',
              }"
            >
              <span
                class="bg-brand text-brand-contrast sticky top-9 float-right whitespace-nowrap rounded px-2 py-1 text-xs tabular-nums"
              >
                {{ clock.format(selection.start) }} – {{ clock.format(selection.end) }} ·
                {{ format(selection.end - selection.start) }}
              </span>
            </div>
            <div
              v-if="now.getTime() >= day.start && now.getTime() < day.end"
              class="bg-danger pointer-events-none absolute inset-x-0 z-[3] h-px"
              :style="{ top: (now.getTime() - day.start) * scale + 'px' }"
            />
          </div>
        </section>
      </div>
    </div>
  </div>
</template>

<style scoped>
.entry {
  --ink: color-mix(in oklab, var(--tone) 65%, var(--color-content-muted));
}
.band {
  position: absolute;
  inset: 0;
  height: 1px;
  width: 100%;
  overflow: visible;
  pointer-events: none;
  fill: color-mix(in oklab, var(--tone) 12%, var(--color-surface));
  stroke: color-mix(in oklab, var(--ink) 45%, transparent);
  stroke-width: 1;
}
.mirror {
  transform: scaleX(-1);
}
.rail {
  position: absolute;
  overflow: visible;
  pointer-events: none;
  z-index: 2;
}
.bar {
  pointer-events: fill;
  cursor: pointer;
  fill: var(--tone);
  stroke: var(--color-surface);
  stroke-width: 0.6px;
  paint-order: stroke;
}
.track-card {
  z-index: 2;
  background: transparent;
}
.entry:is(:hover, :focus-within, .is-active) {
  --ink: var(--color-brand);
}
.entry:is(:hover, :focus-within, .is-active) .band {
  z-index: 1;
  stroke: var(--ink);
  fill: color-mix(in oklab, var(--tone) 23%, var(--color-surface));
  stroke-width: 1.6;
}
.entry:is(:hover, :focus-within, .is-active) .bar {
  fill: color-mix(in oklab, var(--color-brand) 40%, var(--color-content));
}
.entry:is(:hover, :focus-within) .bar {
  fill: var(--color-content);
}
.is-draft .bar,
.is-draft .track-card {
  pointer-events: none;
}
</style>
