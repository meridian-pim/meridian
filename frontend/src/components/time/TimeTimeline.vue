<script setup lang="ts">
import { computed, ref, watch, nextTick } from 'vue'
import { useElementSize, useNow, useScroll } from '@vueuse/core'
import { useI18n } from 'vue-i18n'
import type { TimeRecordOut } from '@/api/time'
import { useTimeDuration } from '@/composables/useTimeDuration'
import { formatCivilDateLabel, formatYmdInZone, dayBoundsIso } from '@/lib/datetime'
import { tagsFromDescription } from '@/lib/timeTags'
import { useAuthStore } from '@/stores/auth'
import { groupDays, hour, layoutLane, recordLink, scale, type TrackItem } from './timeTracks'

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
const { height } = useElementSize(viewport)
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
    end: record.ended_at ? Date.parse(record.ended_at) : now.value.getTime(),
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
const total = computed(() => {
  const last = days.value.at(-1)
  return last ? last.offset + last.size : 0
})
const visible = computed(() =>
  days.value.filter(
    (d) => d.offset + d.size >= y.value - 300 && d.offset <= y.value + height.value + 300,
  ),
)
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
      <span />
      <div class="border-border-subtle border-l py-2">{{ t('app.time.planned') }}</div>
      <div class="text-brand border-border-subtle border-l py-2">{{ t('app.time.actual') }}</div>
    </div>
    <div
      ref="viewport"
      class="min-h-0 flex-1 overflow-auto [overflow-anchor:none]"
      data-testid="time-scroll"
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
              :data-testid="index ? 'actual' : 'planned'"
            >
              <template v-for="b in lane.blocks" :key="b.id">
                <span
                  class="pointer-events-none absolute rounded-sm"
                  :class="highlighted(b) ? 'ring-brand ring-1' : ''"
                  :style="{
                    top: b.top + 'px',
                    height: Math.max(1, b.height) + 'px',
                    backgroundColor: tone(b),
                    width: 12 / b.columns + 'px',
                    left: index ? (b.column * 12) / b.columns + 'px' : undefined,
                    right: !index ? (b.column * 12) / b.columns + 'px' : undefined,
                  }"
                />
                <button
                  type="button"
                  class="text-content absolute flex flex-col justify-center overflow-hidden rounded-md px-2 text-left text-sm hover:underline focus-visible:ring-2 focus-visible:ring-brand"
                  :data-testid="b.draft ? 'time-draft' : b.record ? 'time-actual' : 'time-planned'"
                  :data-key="b.id"
                  :title="label(b) + ' · ' + clock.format(b.start) + ' – ' + clock.format(b.end)"
                  :disabled="b.draft"
                  :aria-pressed="highlighted(b)"
                  :style="{
                    top: b.label + 'px',
                    height: b.size + 'px',
                    left: index ? '16px' : '4px',
                    right: index ? '4px' : '16px',
                    '--tone': tone(b),
                    background:
                      'color-mix(in oklch,var(--tone) ' +
                      (index ? 11 : 8) +
                      '%,var(--color-surface))',
                    boxShadow: highlighted(b) ? 'inset 0 0 0 2px var(--color-brand)' : undefined,
                  }"
                  @click="b.record ? emit('select', b.record) : emit('plan', b.source)"
                  @contextmenu="
                    b.record && ($event.preventDefault(), emit('context', b.record, $event))
                  "
                >
                  <span class="w-full truncate font-medium"
                    ><span
                      v-if="b.record && !b.record.ended_at"
                      class="bg-brand mr-1 inline-block size-2 rounded-full"
                      data-testid="time-live"
                    />{{ b.title || t('app.time.untitled') }}</span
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
              </template>
            </div>
            <div
              v-if="now.getTime() >= day.start && now.getTime() < day.end"
              class="bg-danger pointer-events-none absolute inset-x-0 h-px"
              :style="{ top: (now.getTime() - day.start) * scale + 'px' }"
            />
          </div>
        </section>
      </div>
    </div>
  </div>
</template>
