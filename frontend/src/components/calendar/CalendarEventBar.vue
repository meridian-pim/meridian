<script setup lang="ts">
import type { EventDisplayInfo } from '@fullcalendar/vue3'
import { Bell, Lock, LockOpen, Square, SquareCheck, Timer } from '@lucide/vue'
import { useResizeObserver } from '@vueuse/core'
import { computed, nextTick, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import FollowCursorInfo from '@/components/common/FollowCursorInfo.vue'
import { Badge } from '@/components/ui/badge'
import { tagBadgeStyle } from '@/lib/tags'

import CalendarPreviewNote from './CalendarPreviewNote.vue'
import { formatCalendarRange, formatDragEdge, isAllDayMultiDay } from './eventTime'
import { isTimedEventLive } from './occurrence'

const INLINE_DECORATION_MIN_WIDTH = 101
const DETAIL_ROW_HEIGHT = 16
const MIN_DETAIL_WIDTH = 40

const props = withDefaults(
  defineProps<{
    arg: EventDisplayInfo
    timeZone: string
    tagLimit?: number | null
  }>(),
  { tagLimit: 2 },
)

const { t, locale } = useI18n()
const contentElement = ref<HTMLElement | null>(null)
const titleElement = ref<HTMLElement | null>(null)
const timeMeasureElement = ref<HTMLElement | null>(null)
const detailsRow = ref<HTMLElement | null>(null)
const tagBadgeGroup = ref<HTMLElement | null>(null)
const availableHeight = ref(0)
const availableWidth = ref(0)
const titleHeight = ref(0)
const timeTextWidth = ref(0)
const tagBadgesOverflow = ref(false)
const readOnly = computed(() => props.arg.event.extendedProps.readOnly === true)
const overlay = computed(() => {
  const value = props.arg.event.extendedProps.overlay
  return value === 'patch' || value === 'hide' || value === 'add' || value === 'none'
    ? value
    : 'none'
})
const overlayMarked = computed(() => overlay.value === 'patch' || overlay.value === 'add')
const overlayHidden = computed(() => props.arg.event.extendedProps.overlayHidden === true)
const overlayHasCoverage = computed(
  () =>
    overlay.value === 'patch' ||
    overlay.value === 'add' ||
    overlay.value === 'hide' ||
    overlayHidden.value,
)
const isTask = computed(() => props.arg.event.extendedProps.kind === 'task')
const taskTimeRole = computed(() => {
  const value = props.arg.event.extendedProps.taskTimeRole
  return value === 'start' || value === 'end' ? value : null
})
const isTime = computed(() => props.arg.event.extendedProps.kind === 'time')
const running = computed(() => props.arg.event.extendedProps.running === true)
const cancelled = computed(() => props.arg.event.extendedProps.cancelled === true)
const completed = computed(() => props.arg.event.extendedProps.completed === true)
const hasReminder = computed(() => props.arg.event.extendedProps.hasReminder === true)
const isMonth = computed(() => props.arg.view.type.startsWith('dayGrid'))
const compactWidth = computed(
  () => availableWidth.value > 0 && availableWidth.value < INLINE_DECORATION_MIN_WIDTH,
)
const focusAnchor = computed(() => contentElement.value?.closest<HTMLElement>('.meridian-event'))
const narrowColumn = computed(() => availableWidth.value > 0 && availableWidth.value < 44)
const hasMeasuredLayout = computed(
  () => availableHeight.value > 0 && availableWidth.value > 0 && titleHeight.value > 0,
)
const remainingHeight = computed(() => Math.max(0, availableHeight.value - titleHeight.value))
const eventStartIso = computed(
  () => props.arg.event.startStr || props.arg.event.start?.toISOString() || '',
)
const eventEndIso = computed(() => {
  const fromStr = props.arg.event.endStr
  if (typeof fromStr === 'string' && fromStr) return fromStr
  const end = props.arg.event.end
  return end ? end.toISOString() : null
})
const rangeText = computed(() =>
  formatCalendarRange(
    eventStartIso.value,
    taskTimeRole.value || running.value ? null : eventEndIso.value,
    props.arg.event.allDay,
    props.timeZone,
    locale.value,
  ),
)
const barTimeText = computed(() => {
  if (isMonth.value || !rangeText.value) return ''
  if (props.arg.event.allDay) {
    return isAllDayMultiDay(eventStartIso.value, eventEndIso.value, props.timeZone)
      ? rangeText.value
      : ''
  }
  return timeLine.value
})
const showTime = computed(() => {
  if (!barTimeText.value) return false
  if (!hasMeasuredLayout.value) return !props.arg.isShort
  return (
    remainingHeight.value >= DETAIL_ROW_HEIGHT &&
    timeTextWidth.value > 0 &&
    timeTextWidth.value <= availableWidth.value
  )
})
// 点状待办只有一行，宽度充足时把真实边界时间接在标题后。
const inlineEdge = computed(
  () =>
    taskTimeRole.value &&
    !isMonth.value &&
    !props.arg.event.allDay &&
    !showTime.value &&
    availableWidth.value >= 140,
)
const titleText = computed(
  () =>
    props.arg.event.title || t(isTime.value ? 'app.calendar.timeRecord' : 'app.calendar.untitled'),
)
const tagColorMap = computed(() => {
  const raw = props.arg.event.extendedProps.tagColorMap
  return raw && typeof raw === 'object' ? (raw as Record<string, string | null>) : {}
})
const tags = computed(() => {
  const raw = props.arg.event.extendedProps.tags
  return Array.isArray(raw) ? (raw as string[]) : []
})
const visibleTags = computed(() =>
  props.tagLimit === null ? tags.value : tags.value.slice(0, props.tagLimit),
)
const showTags = computed(() => visibleTags.value.length > 0)
const showAdditionalDetails = computed(() => {
  if (isMonth.value || taskTimeRole.value || !showTags.value) {
    return false
  }
  if (!hasMeasuredLayout.value) return !props.arg.isShort
  const requiredRows = 1 + Number(showTime.value) + Number(showFooter.value)
  return (
    remainingHeight.value >= DETAIL_ROW_HEIGHT * requiredRows &&
    availableWidth.value >= MIN_DETAIL_WIDTH
  )
})
// 标签区使用标题和时间后的剩余高度；完整徽章放不下时改在标题旁显示色点。
const showTagBadges = computed(
  () => showAdditionalDetails.value && showTags.value && !tagBadgesOverflow.value,
)
const showTagDotsInTitle = computed(
  () =>
    !narrowColumn.value &&
    !inlineEdge.value &&
    showTags.value &&
    (!showAdditionalDetails.value || tagBadgesOverflow.value),
)
const showTitleIcon = computed(() => !compactWidth.value)
const showFooter = computed(
  () =>
    !isMonth.value &&
    !taskTimeRole.value &&
    !narrowColumn.value &&
    (isTask.value || readOnly.value || isTime.value || hasReminder.value) &&
    (!hasMeasuredLayout.value
      ? !props.arg.isShort
      : remainingHeight.value >= DETAIL_ROW_HEIGHT * (showTime.value ? 2 : 1)),
)
const showTitleLock = computed(
  () => readOnly.value && !isMonth.value && (!compactWidth.value || showFooter.value),
)
const showCompactTitle = computed(
  () =>
    isMonth.value ||
    Boolean(taskTimeRole.value) ||
    (availableHeight.value > 0 && availableHeight.value < 32),
)
const calendarName = computed(() => {
  const name = props.arg.event.extendedProps.calendarName
  return typeof name === 'string' && name ? name : ''
})
const location = computed(() => {
  const value = props.arg.event.extendedProps.location
  return typeof value === 'string' && value ? value : ''
})
const statusLabel = computed(() => {
  const key = String(props.arg.event.extendedProps.status ?? '').toUpperCase()
  if (key === 'CONFIRMED') return t('app.calendar.editor.statusConfirmed')
  if (key === 'TENTATIVE') return t('app.calendar.editor.statusTentative')
  if (key === 'CANCELLED') return t('app.calendar.editor.statusCancelled')
  if (key === 'COMPLETED') return t('app.calendar.editor.statusCompleted')
  return key || ''
})
const timeLine = computed(() => {
  const text = rangeText.value
  if (!text || props.arg.event.allDay) return text
  if (taskTimeRole.value === 'end') return `- ${text}`
  if (taskTimeRole.value === 'start' || running.value || !eventEndIso.value) return `${text} -`
  return text
})
const kindLabel = computed(() => {
  if (isTask.value) return t('app.calendar.task')
  if (isTime.value) return t('app.calendar.timeRecord')
  return t('app.calendar.details.relatedEvent')
})
const live = computed(
  () =>
    !cancelled.value &&
    !completed.value &&
    (running.value ||
      isTimedEventLive(
        props.arg.event.allDay,
        props.arg.event.start,
        props.arg.event.end,
        new Date(),
      )),
)
const showDragTimes = computed(
  () => props.arg.isDragging || props.arg.isMirror || props.arg.isResizing,
)
const dragStart = computed(() => {
  const iso = eventStartIso.value
  if (!iso) return ''
  return formatDragEdge(iso, props.arg.event.allDay, props.timeZone, locale.value, 'start')
})
const dragEnd = computed(() => {
  const iso = eventEndIso.value
  if (!iso) return ''
  return formatDragEdge(iso, props.arg.event.allDay, props.timeZone, locale.value, 'end')
})

function colorForTag(name: string): string | null {
  return tagColorMap.value[name] ?? null
}

function tagDotStyle(name: string): Record<string, string> | undefined {
  const color = colorForTag(name)
  return color ? { backgroundColor: color } : undefined
}

useResizeObserver(contentElement, (entries) => {
  const { height, width } = entries[0]?.contentRect ?? {}
  let sizeChanged = false
  if (height !== undefined && Math.abs(height - availableHeight.value) > 0.5) {
    availableHeight.value = height
    sizeChanged = true
  }
  if (width !== undefined && Math.abs(width - availableWidth.value) > 0.5) {
    availableWidth.value = width
    sizeChanged = true
  }
  if (sizeChanged) {
    tagBadgesOverflow.value = false
    void nextTick(updateTagBadgeOverflow)
  }
})

useResizeObserver(titleElement, (entries) => {
  const height = entries[0]?.contentRect.height
  if (height !== undefined && Math.abs(height - titleHeight.value) > 0.5) {
    titleHeight.value = height
  }
})

useResizeObserver(timeMeasureElement, (entries) => {
  const width = entries[0]?.contentRect.width
  if (width !== undefined && Math.abs(width - timeTextWidth.value) > 0.5) {
    timeTextWidth.value = width
  }
})

function updateTagBadgeOverflow(): void {
  if (!showAdditionalDetails.value || !showTags.value) {
    tagBadgesOverflow.value = false
    return
  }
  const row = detailsRow.value
  const badgeGroup = tagBadgeGroup.value
  if (tagBadgesOverflow.value || !row || !badgeGroup) return
  const rowBounds = row.getBoundingClientRect()
  const badgeBounds = badgeGroup.getBoundingClientRect()
  tagBadgesOverflow.value =
    badgeBounds.bottom > rowBounds.bottom + 0.5 ||
    badgeGroup.scrollWidth > badgeGroup.clientWidth + 0.5 ||
    badgeGroup.scrollHeight > badgeGroup.clientHeight + 0.5
}

useResizeObserver(detailsRow, () => {
  if (!tagBadgesOverflow.value) void nextTick(updateTagBadgeOverflow)
})

useResizeObserver(tagBadgeGroup, () => {
  if (!tagBadgesOverflow.value) void nextTick(updateTagBadgeOverflow)
})

watch([visibleTags, showAdditionalDetails, titleHeight], () => {
  tagBadgesOverflow.value = false
  void nextTick(updateTagBadgeOverflow)
})
</script>

<template>
  <FollowCursorInfo :disabled="showDragTimes" :focus-anchor="focusAnchor">
    <div
      class="@container relative flex h-full text-(color:--meridian-event-text) min-h-0 w-full min-w-0 items-stretch"
      :class="{
        'overflow-hidden': !showDragTimes,
        'overflow-visible': showDragTimes,
        'line-through': cancelled || completed,
        'meridian-event-overlay': overlayMarked,
        'meridian-event-overlay-hidden': overlayHidden,
      }"
      :aria-label="[titleText, kindLabel, timeLine, location, ...tags].filter(Boolean).join(' · ')"
    >
      <!-- 按外层宽度切换内边距，避免 44px 附近内宽随自身内边距反复跨过阈值。 -->
      <span
        ref="contentElement"
        class="flex min-h-0 min-w-0 flex-1 flex-col px-px @min-[52px]:px-1"
      >
        <span
          class="flex min-h-4 min-w-0 shrink-0 items-start gap-1 leading-4"
          :class="{ 'pr-7': !showFooter && !compactWidth && !isMonth && (isTask || readOnly) }"
        >
          <span
            v-if="live && showTitleIcon && !isTime"
            class="bg-brand size-1.5 shrink-0 rounded-full"
            data-testid="event-live"
            aria-hidden="true"
          />
          <Timer
            v-if="isTime && !showFooter && showTitleIcon"
            class="size-3 shrink-0"
            aria-hidden="true"
          />
          <span
            ref="titleElement"
            class="min-w-0 wrap-anywhere font-semibold leading-4"
            :class="[
              showCompactTitle ? 'line-clamp-1' : narrowColumn ? 'line-clamp-4' : 'line-clamp-2',
              showTagDotsInTitle ? 'flex-initial' : 'flex-1',
            ]"
            data-calendar-event-title
          >
            {{ titleText }}
          </span>
          <time v-if="inlineEdge" class="shrink-0 text-xs tabular-nums">{{ barTimeText }}</time>
          <span
            v-if="showTagDotsInTitle"
            class="grid max-h-4 min-w-0 shrink-0 grid-flow-col grid-rows-2 gap-0.5"
            data-testid="calendar-tag-dots"
          >
            <span
              v-for="name in visibleTags.slice(0, 4)"
              :key="name"
              class="size-1.5 rounded-full"
              :class="{ 'bg-content-muted': !colorForTag(name) }"
              :style="tagDotStyle(name)"
              :title="name"
              aria-hidden="true"
            />
          </span>
        </span>
        <span
          v-if="showTime"
          class="flex h-4 min-w-0 shrink-0 items-center overflow-hidden text-xs leading-4"
        >
          <time class="whitespace-nowrap tabular-nums">{{ barTimeText }}</time>
        </span>
        <span
          v-if="showAdditionalDetails"
          ref="detailsRow"
          class="flex min-h-0 min-w-0 flex-1 flex-col items-start gap-1 overflow-hidden text-xs leading-4"
        >
          <span
            v-if="showTagBadges"
            ref="tagBadgeGroup"
            class="flex w-full min-w-0 flex-wrap content-start items-start gap-1"
          >
            <Badge
              v-for="name in visibleTags"
              :key="name"
              class="max-w-full whitespace-normal break-words px-1 py-0 text-[10px] leading-4"
              :variant="colorForTag(name) ? undefined : 'secondary'"
              :style="tagBadgeStyle(colorForTag(name) ?? undefined)"
            >
              #{{ name }}
            </Badge>
          </span>
        </span>
        <span
          v-if="showFooter || (!isMonth && !compactWidth && (isTask || readOnly))"
          class="mt-auto flex h-4 shrink-0 items-center gap-1"
          :class="{ 'absolute bottom-0 right-1': !showFooter }"
          data-testid="calendar-attributes"
        >
          <component
            :is="completed ? SquareCheck : Square"
            v-if="isTask"
            class="size-3 shrink-0"
            :aria-label="t('app.calendar.task')"
          />
          <Timer v-if="isTime && showFooter" class="size-3 shrink-0" aria-hidden="true" />
          <LockOpen
            v-if="showTitleLock && overlayHasCoverage"
            class="size-3 shrink-0"
            data-testid="event-readonly-lock"
            :aria-label="t('app.calendar.readonlyOverlayLock')"
          />
          <Lock
            v-else-if="showTitleLock"
            class="size-3 shrink-0"
            data-testid="event-readonly-lock"
            :aria-label="t('app.calendar.readonlyLock')"
          />
          <Bell v-if="showFooter && hasReminder" class="size-3 shrink-0" aria-hidden="true" />
        </span>
      </span>
      <span
        v-if="barTimeText"
        ref="timeMeasureElement"
        class="pointer-events-none absolute left-0 top-0 h-4 w-max invisible whitespace-nowrap text-xs leading-4 tabular-nums"
        aria-hidden="true"
      >
        {{ barTimeText }}
      </span>
      <div
        v-if="showDragTimes && (dragStart || dragEnd)"
        class="pointer-events-none absolute inset-0 z-10 text-xs tabular-nums text-content"
        aria-hidden="true"
      >
        <span
          v-if="dragStart"
          data-testid="event-drag-start"
          class="meridian-event-drag-edge"
          :class="
            arg.event.allDay
              ? 'absolute top-1/2 right-full mr-1 -translate-y-1/2'
              : 'absolute bottom-full left-1/2 mb-0.5 -translate-x-1/2'
          "
        >
          {{ dragStart }}
        </span>
        <span
          v-if="dragEnd"
          data-testid="event-drag-end"
          class="meridian-event-drag-edge"
          :class="
            arg.event.allDay
              ? 'absolute top-1/2 left-full ml-1 -translate-y-1/2'
              : 'absolute top-full left-1/2 mt-0.5 -translate-x-1/2'
          "
        >
          {{ dragEnd }}
        </span>
      </div>
    </div>
    <template #content>
      <div class="flex max-w-full flex-col gap-1 text-left wrap-anywhere">
        <p class="line-clamp-3 text-sm font-semibold">{{ titleText }}</p>
        <p class="text-content-muted">
          {{ kindLabel }}<span v-if="readOnly"> · {{ t('app.calendar.readonlyLock') }}</span>
        </p>
        <p
          v-if="
            isTime &&
            arg.event.extendedProps.linkedTitle &&
            arg.event.extendedProps.linkedTitle !== titleText
          "
        >
          {{ arg.event.extendedProps.linkedTitle }}
        </p>
        <p v-if="overlayHidden">{{ t('app.calendar.overlayInfo.hiddenItems') }}</p>
        <p v-if="isTime && running">{{ t('app.time.running') }}</p>
        <p v-if="timeLine">{{ t('app.calendar.details.time') }}：{{ timeLine }}</p>
        <p v-if="location" class="line-clamp-2">
          {{ t('app.calendar.preview.location') }}：{{ location }}
        </p>
        <p v-if="calendarName" class="line-clamp-2">
          {{ t('app.calendar.preview.calendar') }}：{{ calendarName }}
        </p>
        <div v-if="tags.length" class="flex max-h-16 flex-wrap items-center gap-1 overflow-hidden">
          <span>{{ t('app.calendar.filter.tag') }}：</span>
          <Badge
            v-for="name in tags"
            :key="name"
            class="max-w-full whitespace-normal break-words px-1 py-0 text-[10px] leading-4"
            :variant="colorForTag(name) ? undefined : 'secondary'"
            :style="tagBadgeStyle(colorForTag(name) ?? undefined)"
          >
            #{{ name }}
          </Badge>
        </div>
        <CalendarPreviewNote
          v-if="arg.event.extendedProps.previewResourceId != null"
          :resource-id="arg.event.extendedProps.previewResourceId"
          :task="isTask"
        />
        <p v-if="statusLabel">{{ t('app.calendar.editor.status') }}：{{ statusLabel }}</p>
      </div>
    </template>
  </FollowCursorInfo>
</template>
