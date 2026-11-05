<script setup lang="ts">
import { nextTick, onUnmounted, ref, watch } from 'vue'

import { cn } from '@/lib/utils'

const props = defineProps<{
  open: boolean
  split: boolean
  ariaLabel?: string
}>()

const emit = defineEmits<{
  'update:open': [value: boolean]
}>()

const panelRef = ref<HTMLElement | null>(null)
let triggerEl: HTMLElement | null = null

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'

function restoreTrigger(): void {
  const target = triggerEl
  triggerEl = null
  if (target?.isConnected) target.focus()
}

watch(
  () => props.open,
  async (isOpen, wasOpen) => {
    if (isOpen) {
      if (wasOpen === true) return
      const active = document.activeElement
      triggerEl = active instanceof HTMLElement ? active : null
      await nextTick()
      panelRef.value?.focus()
    }
  },
  { immediate: true },
)

onUnmounted(() => {
  if (triggerEl) restoreTrigger()
})

function onPanelKeydown(event: KeyboardEvent): void {
  if (props.split || event.key !== 'Tab') return
  const root = panelRef.value
  if (!root) return
  const nodes = [...root.querySelectorAll<HTMLElement>(FOCUSABLE)].filter((el) => {
    if (el.hasAttribute('disabled') || el.getAttribute('aria-hidden') === 'true') return false
    return el.getClientRects().length > 0
  })
  if (nodes.length === 0) {
    event.preventDefault()
    root.focus()
    return
  }
  const first = nodes[0]
  const last = nodes[nodes.length - 1]
  if (first == null || last == null) return
  const active = document.activeElement
  if (event.shiftKey && (active === first || active === root)) {
    event.preventDefault()
    last.focus()
    return
  }
  if (!event.shiftKey && active === last) {
    event.preventDefault()
    first.focus()
  }
}

function requestClose(): void {
  emit('update:open', false)
}
</script>

<template>
  <!--
    每个 /app 页只挂这一块。详情 / 编辑 / 历史由父级互斥切 slot，不要再叠第二块侧栏。
    同一棵 aside + slot，只用 class 切换分屏 / 右侧抽屉。不要 v-if 两套根节点，
    否则拖过 1200px 会卸掉正在编辑的表单（docs/11 §4.7 / §7.1）。
    开合用 Transition 做离场，分屏门槛不要改。
  -->
  <Transition name="detail-overlay">
    <div
      v-if="open && !split"
      class="absolute inset-0 z-overlay bg-black/80"
      data-testid="detail-overlay"
      aria-hidden="true"
      @click="requestClose"
    />
  </Transition>
  <Transition name="detail-panel" @after-leave="restoreTrigger">
    <aside
      v-if="open"
      ref="panelRef"
      tabindex="-1"
      data-testid="detail-panel"
      :data-split="split ? 'true' : 'false'"
      :role="split ? undefined : 'dialog'"
      :aria-modal="split ? undefined : 'true'"
      :aria-label="ariaLabel"
      :class="
        cn(
          'border-border-subtle bg-surface flex h-full min-h-0 flex-col overflow-hidden border-l outline-none',
          split
            ? 'w-[min(100%,clamp(24rem,34vw,36rem))] shrink-0'
            : 'absolute inset-y-0 right-0 z-overlay w-[min(100%,clamp(24rem,34vw,36rem))] shadow-lg',
        )
      "
      @keydown="onPanelKeydown"
    >
      <slot />
    </aside>
  </Transition>
</template>

<style>
.detail-overlay-enter-active {
  transition: opacity var(--duration-slow) var(--ease-enter);
}
.detail-overlay-leave-active {
  transition: opacity var(--duration-slow) var(--ease-exit);
}
.detail-overlay-enter-from,
.detail-overlay-leave-to {
  opacity: 0;
}

.detail-panel-enter-active {
  transition:
    transform var(--duration-slow) var(--ease-enter),
    max-width var(--duration-slow) var(--ease-enter);
}
.detail-panel-leave-active {
  transition:
    transform var(--duration-slow) var(--ease-exit),
    max-width var(--duration-slow) var(--ease-exit);
}
.detail-panel-enter-from:not([data-split='true']),
.detail-panel-leave-to:not([data-split='true']) {
  transform: translateX(var(--motion-panel-offset));
}
.detail-panel-enter-from[data-split='true'],
.detail-panel-leave-to[data-split='true'] {
  max-width: 0;
}

@media (prefers-reduced-motion: reduce) {
  .detail-panel-enter-from,
  .detail-panel-leave-to,
  .detail-panel-enter-to,
  .detail-panel-leave-from {
    transform: none;
  }
}
</style>
