<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import type { Theme } from '@/stores/ui'

defineProps<{
  hidden: boolean
  canOpenApp: boolean
}>()

const emit = defineEmits<{
  refresh: []
  theme: [theme: Theme]
  openApp: []
  copyLink: []
}>()

const { t } = useI18n()
const open = ref(false)
const root = ref<HTMLElement | null>(null)

function close(): void {
  open.value = false
}

function onDocumentPointer(event: MouseEvent): void {
  if (!open.value || root.value == null) return
  if (!root.value.contains(event.target as Node)) close()
}

function onKey(event: KeyboardEvent): void {
  if (event.key === 'Escape') close()
}

function refreshWidget(): void {
  emit('refresh')
  close()
}

function openApp(): void {
  emit('openApp')
  close()
}

function copyLink(): void {
  emit('copyLink')
  close()
}

onMounted(() => {
  document.addEventListener('mousedown', onDocumentPointer)
  document.addEventListener('keydown', onKey)
})

onUnmounted(() => {
  document.removeEventListener('mousedown', onDocumentPointer)
  document.removeEventListener('keydown', onKey)
})

function pickTheme(theme: Theme): void {
  emit('theme', theme)
  close()
}
</script>

<template>
  <div v-if="!hidden" ref="root" class="absolute top-1 right-1 z-sticky">
    <button
      type="button"
      class="text-content-muted hover:text-content focus-visible:text-content size-5 rounded-sm text-xs leading-none"
      :aria-label="t('widget.menu.open')"
      :aria-expanded="open"
      @click="open = !open"
    >
      ⋯
    </button>
    <Transition name="widget-menu">
      <div
        v-if="open"
        class="border-border-subtle bg-surface-raised shadow-raised absolute top-6 right-0 w-40 rounded-lg border py-1 text-xs duration-base"
        :aria-hidden="!open"
        :style="{ pointerEvents: open ? 'auto' : 'none' }"
        role="menu"
      >
        <button
          type="button"
          class="hover:bg-surface-sunken w-full px-3 py-1.5 text-left"
          role="menuitem"
          @click="refreshWidget"
        >
          {{ t('widget.menu.refresh') }}
        </button>
        <button
          type="button"
          class="hover:bg-surface-sunken w-full px-3 py-1.5 text-left"
          role="menuitem"
          @click="pickTheme('light')"
        >
          {{ t('widget.menu.themeLight') }}
        </button>
        <button
          type="button"
          class="hover:bg-surface-sunken w-full px-3 py-1.5 text-left"
          role="menuitem"
          @click="pickTheme('dark')"
        >
          {{ t('widget.menu.themeDark') }}
        </button>
        <button
          type="button"
          class="hover:bg-surface-sunken w-full px-3 py-1.5 text-left"
          role="menuitem"
          @click="pickTheme('auto')"
        >
          {{ t('widget.menu.themeAuto') }}
        </button>
        <button
          v-if="canOpenApp"
          type="button"
          class="hover:bg-surface-sunken w-full px-3 py-1.5 text-left"
          role="menuitem"
          @click="openApp"
        >
          {{ t('widget.menu.openApp') }}
        </button>
        <button
          type="button"
          class="hover:bg-surface-sunken w-full px-3 py-1.5 text-left"
          role="menuitem"
          @click="copyLink"
        >
          {{ t('widget.menu.copyLink') }}
        </button>
      </div>
    </Transition>
  </div>
</template>

<style scoped>
.widget-menu-enter-active {
  transition:
    opacity var(--duration-base) var(--ease-enter),
    transform var(--duration-base) var(--ease-enter);
}

.widget-menu-leave-active {
  transition:
    opacity var(--duration-base) var(--ease-exit),
    transform var(--duration-base) var(--ease-exit);
}

.widget-menu-enter-from,
.widget-menu-leave-to {
  opacity: 0;
  transform: translateY(var(--motion-distance)) scale(var(--motion-scale));
}
</style>
