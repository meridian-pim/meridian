<script setup lang="ts">
import { useEventListener, useResizeObserver } from '@vueuse/core'
import { nextTick, ref, watch } from 'vue'

const props = withDefaults(
  defineProps<{
    disabled?: boolean
    focusAnchor?: HTMLElement | null
  }>(),
  { disabled: false, focusAnchor: null },
)

const visible = ref(false)
const x = ref(0)
const y = ref(0)
const panelRef = ref<HTMLElement | null>(null)

function clampToViewport(): void {
  const el = panelRef.value
  if (!el) return
  const pad = 8
  const rect = el.getBoundingClientRect()
  x.value = Math.min(Math.max(pad, x.value), window.innerWidth - rect.width - pad)
  y.value = Math.min(Math.max(pad, y.value), window.innerHeight - rect.height - pad)
}

useResizeObserver(panelRef, clampToViewport)
useEventListener(
  () => props.focusAnchor,
  'focus',
  () => {
    const anchor = props.focusAnchor
    if (
      props.disabled ||
      !anchor?.matches(':focus-visible') ||
      window.matchMedia?.('(any-hover: none)').matches
    )
      return
    const rect = anchor.getBoundingClientRect()
    visible.value = true
    x.value = rect.left
    y.value = rect.bottom + 6
    void nextTick(clampToViewport)
  },
)
useEventListener(() => props.focusAnchor, 'blur', onLeave)

function onMove(event: MouseEvent | PointerEvent): void {
  // 触摸结束会产生兼容鼠标事件，只有真正的鼠标移动才触发预览。
  if (
    props.disabled ||
    ('pointerType' in event && event.pointerType !== 'mouse') ||
    event.buttons !== 0
  ) {
    onLeave()
    return
  }
  visible.value = true
  x.value = event.clientX + 12
  y.value = event.clientY + 12
  void nextTick(clampToViewport)
}

useEventListener(() => (visible.value ? window : null), 'pointerdown', onLeave, { capture: true })
useEventListener(() => (visible.value ? window : null), 'scroll', onLeave, { capture: true })
useEventListener(() => (visible.value ? window : null), 'blur', onLeave)
useEventListener(() => (visible.value ? window : null), 'keydown', onLeave, { capture: true })

function onLeave(): void {
  visible.value = false
}

watch(
  () => props.disabled,
  (disabled) => {
    if (disabled) visible.value = false
  },
)
</script>

<template>
  <div
    class="contents"
    data-slot="follow-cursor-info"
    @pointermove="focusAnchor && onMove($event)"
    @mousemove="!focusAnchor && onMove($event)"
    @pointerleave="onLeave"
    @mouseleave="onLeave"
    @pointercancel="onLeave"
    @click.capture="onLeave"
  >
    <slot />
    <Teleport v-if="visible && !disabled" to="body">
      <div
        ref="panelRef"
        class="bg-popover text-popover-foreground pointer-events-none fixed z-50 max-h-[calc(100dvh-1rem)] max-w-[min(21rem,calc(100vw-1rem))] overflow-hidden rounded-md border px-3 py-2 text-xs shadow-md"
        role="tooltip"
        data-slot="follow-cursor-content"
        :style="{ left: `${x}px`, top: `${y}px` }"
      >
        <slot name="content" />
      </div>
    </Teleport>
  </div>
</template>
