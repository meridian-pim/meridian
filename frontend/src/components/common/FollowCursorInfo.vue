<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'

const props = withDefaults(
  defineProps<{
    disabled?: boolean
  }>(),
  { disabled: false },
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

function onMove(event: MouseEvent): void {
  if (props.disabled) return
  visible.value = true
  x.value = event.clientX + 12
  y.value = event.clientY + 12
  void nextTick(clampToViewport)
}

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
  <div class="contents" data-slot="follow-cursor-info" @mousemove="onMove" @mouseleave="onLeave">
    <slot />
    <Teleport v-if="visible && !disabled" to="body">
      <div
        ref="panelRef"
        class="bg-popover text-popover-foreground pointer-events-none fixed z-50 max-w-xs rounded-md border px-3 py-2 text-xs shadow-md"
        role="tooltip"
        data-slot="follow-cursor-content"
        :style="{ left: `${x}px`, top: `${y}px` }"
      >
        <slot name="content" />
      </div>
    </Teleport>
  </div>
</template>
