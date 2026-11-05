<script setup lang="ts">
import { Bell, Lock, SquareCheck } from '@lucide/vue'
import { computed } from 'vue'
import { usePreferredReducedMotion } from '@vueuse/core'
import { useI18n } from 'vue-i18n'
import { Motion } from 'motion-v'

import { Badge } from '@/components/ui/badge'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { tagBadgeStyle } from '@/lib/tags'
import { cn } from '@/lib/utils'
import { useUiStore } from '@/stores/ui'

const props = defineProps<{
  title: string
  timeText?: string
  tags?: string[]
  tagColorMap?: Record<string, string | null>
  kind?: 'event' | 'task'
  running?: boolean
  past?: boolean
  deleted?: boolean
  readOnly?: boolean
  hasReminder?: boolean
  selected?: boolean
  draft?: boolean
  dragging?: boolean
  calendarName?: string
  location?: string
  status?: string | null
  top: number
  height: number
  left: string
  width: string
  color?: string | null
  variant: 'planned' | 'actual'
}>()

const emit = defineEmits<{
  select: []
  resize: [edge: 'start' | 'end', event: PointerEvent]
  context: [event: MouseEvent]
}>()

const { t } = useI18n()
const ui = useUiStore()
const reduced = usePreferredReducedMotion()
const motionOff = computed(() => reduced.value === 'reduce')
const blockMotionDuration = computed(() => {
  if (motionOff.value || ui.motionLevel === 'minimal') return 0
  return ui.motionLevel === 'expressive' ? 0.29 : 0.18
})
const blockLayoutTransition = computed(() => {
  if (motionOff.value || blockMotionDuration.value === 0 || props.dragging) return undefined
  const duration = `${blockMotionDuration.value * 1000}ms`
  return `height ${duration} linear, top ${duration} linear`
})
const planned = computed(() => props.variant === 'planned')
const isTask = computed(() => props.kind === 'task')
const eventColor = computed(() => props.color || 'var(--color-brand)')
const showMeta = computed(() => props.height >= 32)
const visibleTags = computed(() => (props.tags ?? []).slice(0, 2))
const showTags = computed(() => showMeta.value && visibleTags.value.length > 0)
const showTagDots = computed(() => !showMeta.value && visibleTags.value.length > 0)
const showIcons = computed(() => showMeta.value && (props.hasReminder || props.readOnly))
const showTime = computed(() => showMeta.value && Boolean(props.timeText))
const fill = computed(() => {
  if (props.draft) return 12
  if (planned.value) return 12
  return 42
})

const statusLabel = computed(() => {
  const key = String(props.status ?? '').toUpperCase()
  if (key === 'CONFIRMED') return t('app.calendar.editor.statusConfirmed')
  if (key === 'TENTATIVE') return t('app.calendar.editor.statusTentative')
  if (key === 'CANCELLED') return t('app.calendar.editor.statusCancelled')
  if (key === 'COMPLETED') return t('app.calendar.editor.statusCompleted')
  return key || ''
})

const blockStyle = computed(() => {
  const shadows: string[] = []
  if (props.selected) shadows.push(`inset 0 0 0 2px ${eventColor.value}`)
  if (props.running) shadows.push('0 0 0 2px var(--color-brand)')
  return {
    top: `${props.top}px`,
    height: `${props.height}px`,
    left: props.left,
    width: props.width,
    '--meridian-event-color': eventColor.value,
    backgroundColor: `color-mix(in oklch, var(--meridian-event-color) ${fill.value}%, transparent)`,
    boxShadow: shadows.length ? shadows.join(', ') : undefined,
    transition: blockLayoutTransition.value,
  }
})

const leftBarStyle = computed(() => {
  const color = eventColor.value
  if (isTask.value) {
    return {
      width: '3px',
      backgroundImage: `repeating-linear-gradient(to bottom, ${color} 0, ${color} 3px, transparent 3px, transparent 6px)`,
    }
  }
  if (props.readOnly && !isTask.value) {
    return {
      width: '2px',
      backgroundImage: `repeating-linear-gradient(135deg, ${color} 0, ${color} 2px, var(--color-readonly) 2px, var(--color-readonly) 4px)`,
    }
  }
  return { width: '3px', backgroundColor: color }
})

function colorForTag(name: string): string | null {
  return props.tagColorMap?.[name] ?? null
}

function onClick(): void {
  if (planned.value || props.draft) return
  emit('select')
}

function onContext(event: MouseEvent): void {
  if (planned.value || props.draft) return
  emit('context', event)
}
</script>

<template>
  <Tooltip :disabled="dragging">
    <TooltipTrigger as-child>
      <Motion
        :as="planned || draft ? 'div' : 'button'"
        :type="planned || draft ? undefined : 'button'"
        :data-testid="planned ? 'time-planned' : draft ? 'time-draft' : undefined"
        :initial="motionOff ? false : { opacity: 0 }"
        :animate="{ opacity: past ? 0.9 : 1 }"
        :transition="{ duration: blockMotionDuration }"
        :class="
          cn(
            'absolute flex items-stretch overflow-hidden rounded-md text-left text-xs',
            draft && 'border-brand/50 border border-dashed',
            deleted && 'text-content-muted italic',
          )
        "
        :style="blockStyle"
        @click="onClick"
        @contextmenu.prevent="onContext"
      >
        <span
          v-if="!planned && !draft"
          class="absolute inset-x-0 top-0 z-1 h-1.5 cursor-ns-resize"
          @pointerdown.stop="emit('resize', 'start', $event)"
        />
        <span class="shrink-0 self-stretch" :style="leftBarStyle" aria-hidden="true" />
        <span
          class="flex min-w-0 flex-1 px-1"
          :class="showMeta ? 'flex-col justify-center gap-0 py-0.5' : 'items-center gap-1 py-0.5'"
        >
          <span class="flex min-w-0 items-center gap-1">
            <span
              v-if="running"
              class="bg-brand size-1.5 shrink-0 rounded-full"
              :class="!motionOff && 'animate-pulse'"
              data-testid="time-live"
              aria-hidden="true"
            />
            <SquareCheck v-if="isTask" class="size-3 shrink-0" aria-hidden="true" />
            <span class="truncate font-medium">{{ title }}</span>
          </span>
          <time v-if="showTime" class="shrink-0 text-xs tabular-nums">{{ timeText }}</time>
          <span v-if="showTags" class="flex min-w-0 shrink items-center gap-1">
            <Badge
              v-for="name in visibleTags"
              :key="name"
              class="max-w-16 truncate px-1 py-0 text-[10px] leading-4"
              :variant="colorForTag(name) ? undefined : 'outline'"
              :style="tagBadgeStyle(colorForTag(name) ?? undefined)"
            >
              #{{ name }}
            </Badge>
          </span>
          <span v-else-if="showTagDots" class="flex min-w-0 shrink items-center gap-1">
            <span
              v-for="name in visibleTags"
              :key="name"
              class="size-1.5 shrink-0 rounded-full"
              :class="{ 'bg-content-muted': !colorForTag(name) }"
              :style="colorForTag(name) ? { backgroundColor: colorForTag(name)! } : undefined"
              :title="name"
              aria-hidden="true"
            />
          </span>
          <span v-if="showIcons" class="flex items-center gap-1">
            <Bell v-if="hasReminder" class="size-3 shrink-0" aria-hidden="true" />
            <Lock v-if="readOnly" class="size-3 shrink-0" aria-hidden="true" />
          </span>
        </span>
        <span
          v-if="!planned && !draft"
          class="absolute inset-x-0 bottom-0 z-1 h-1.5 cursor-ns-resize"
          @pointerdown.stop="emit('resize', 'end', $event)"
        />
      </Motion>
    </TooltipTrigger>
    <TooltipContent class="max-w-xs">
      <div class="flex flex-col gap-0.5 text-left">
        <p class="line-clamp-2 font-medium">{{ title }}</p>
        <p v-if="isTask">{{ t('app.calendar.task') }}</p>
        <p v-if="timeText">{{ timeText }}</p>
        <p v-if="location" class="line-clamp-2">{{ location }}</p>
        <p v-if="calendarName" class="line-clamp-2">{{ calendarName }}</p>
        <p v-if="tags?.length" class="line-clamp-2">
          {{ tags.map((name) => `#${name}`).join(' ') }}
        </p>
        <p v-if="running">{{ t('app.time.running') }}</p>
        <p v-if="statusLabel">{{ statusLabel }}</p>
      </div>
    </TooltipContent>
  </Tooltip>
</template>
