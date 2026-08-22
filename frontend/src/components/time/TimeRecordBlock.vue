<script setup lang="ts">
import { computed } from 'vue'
import { usePreferredReducedMotion } from '@vueuse/core'
import { Motion } from 'motion-v'

import { cn } from '@/lib/utils'

defineProps<{
  title: string
  running?: boolean
  muted?: boolean
  deleted?: boolean
  top: number
  height: number
  left: string
  width: string
}>()

const emit = defineEmits<{
  select: []
  resize: [edge: 'start' | 'end', event: PointerEvent]
  context: [event: MouseEvent]
}>()

const reduced = usePreferredReducedMotion()
const motionOff = computed(() => reduced.value === 'reduce')
</script>

<template>
  <Motion
    as="button"
    type="button"
    :initial="motionOff ? false : { opacity: 0 }"
    :animate="{ opacity: 1 }"
    :transition="{ duration: 0.18 }"
    :class="
      cn(
        'absolute overflow-hidden rounded-md border px-1.5 py-0.5 text-left text-xs',
        muted
          ? 'border-border bg-surface-sunken/80 text-content-muted'
          : 'border-brand/30 bg-brand/15 text-content',
        running && 'border-brand bg-brand/25',
        deleted && 'text-content-muted italic',
      )
    "
    :style="{
      top: `${top}px`,
      height: `${height}px`,
      left,
      width,
      transition: motionOff ? undefined : 'height 1s linear, top 1s linear',
    }"
    @click="emit('select')"
    @contextmenu.prevent="emit('context', $event)"
  >
    <span
      class="absolute inset-x-0 top-0 h-1.5 cursor-ns-resize"
      @pointerdown.stop="emit('resize', 'start', $event)"
    />
    <span class="block truncate font-medium">{{ title }}</span>
    <span
      class="absolute inset-x-0 bottom-0 h-1.5 cursor-ns-resize"
      @pointerdown.stop="emit('resize', 'end', $event)"
    />
  </Motion>
</template>
