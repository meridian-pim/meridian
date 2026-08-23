<script setup lang="ts">
import { computed } from 'vue'
import { usePreferredReducedMotion } from '@vueuse/core'
import { Motion } from 'motion-v'

import { cn } from '@/lib/utils'

const props = defineProps<{
  title: string
  running?: boolean
  deleted?: boolean
  top: number
  height: number
  left: string
  width: string
  color?: string | null
  tagColors?: string[]
  variant: 'planned' | 'actual'
}>()

const emit = defineEmits<{
  select: []
  resize: [edge: 'start' | 'end', event: PointerEvent]
  context: [event: MouseEvent]
}>()

const reduced = usePreferredReducedMotion()
const motionOff = computed(() => reduced.value === 'reduce')
const planned = computed(() => props.variant === 'planned')
const fill = computed(() => {
  if (planned.value) return 12
  return props.running ? 55 : 42
})
</script>

<template>
  <Motion
    :as="planned ? 'div' : 'button'"
    :type="planned ? undefined : 'button'"
    :data-testid="planned ? 'time-planned' : undefined"
    :initial="motionOff ? false : { opacity: 0 }"
    :animate="{ opacity: 1 }"
    :transition="{ duration: 0.18 }"
    :class="
      cn(
        'absolute flex items-stretch overflow-hidden rounded-md text-left text-xs',
        planned && 'pointer-events-none',
        deleted && 'text-content-muted italic',
      )
    "
    :style="{
      top: `${top}px`,
      height: `${height}px`,
      left,
      width,
      '--meridian-event-color': color || 'var(--color-brand)',
      backgroundColor: `color-mix(in oklch, var(--meridian-event-color) ${fill}%, transparent)`,
      transition: motionOff ? undefined : 'height 1s linear, top 1s linear',
    }"
    @click="planned ? undefined : emit('select')"
    @contextmenu.prevent="planned ? undefined : emit('context', $event)"
  >
    <span
      v-if="!planned"
      class="absolute inset-x-0 top-0 z-1 h-1.5 cursor-ns-resize"
      @pointerdown.stop="emit('resize', 'start', $event)"
    />
    <span class="meridian-event-bar" aria-hidden="true" />
    <span class="block min-w-0 flex-1 truncate px-1.5 py-0.5 font-medium">{{ title }}</span>
    <span
      v-for="(tagColor, index) in tagColors ?? []"
      :key="index"
      class="meridian-event-tag-bar"
      :style="{ backgroundColor: tagColor }"
      aria-hidden="true"
    />
    <span
      v-if="!planned"
      class="absolute inset-x-0 bottom-0 z-1 h-1.5 cursor-ns-resize"
      @pointerdown.stop="emit('resize', 'end', $event)"
    />
  </Motion>
</template>
