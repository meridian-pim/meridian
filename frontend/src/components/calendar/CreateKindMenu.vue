<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

const open = defineModel<boolean>('open', { default: false })

const props = withDefaults(
  defineProps<{
    x?: number
    y?: number
  }>(),
  { x: 0, y: 0 },
)

const emit = defineEmits<{
  event: []
  task: []
  dismiss: []
}>()

const { t } = useI18n()
const menuRef = ref<HTMLElement | null>(null)
const posX = ref(0)
const posY = ref(0)

function clampMenu(): void {
  const el = menuRef.value
  if (!el) return
  const pad = 8
  const rect = el.getBoundingClientRect()
  posX.value = Math.min(Math.max(pad, posX.value), window.innerWidth - rect.width - pad)
  posY.value = Math.min(Math.max(pad, posY.value), window.innerHeight - rect.height - pad)
}

watch(
  () => [open.value, props.x, props.y] as const,
  ([isOpen, nx, ny]) => {
    if (!isOpen) return
    posX.value = nx ?? 0
    posY.value = ny ?? 0
    void nextTick(clampMenu)
  },
  { immediate: true },
)

function pick(kind: 'event' | 'task'): void {
  open.value = false
  if (kind === 'event') emit('event')
  else emit('task')
}

function onDismiss(): void {
  open.value = false
  emit('dismiss')
}
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="fixed inset-0 z-overlay"
      data-testid="create-kind-menu-backdrop"
      @click="onDismiss"
      @contextmenu.prevent="onDismiss"
    />
    <div
      v-if="open"
      ref="menuRef"
      data-testid="create-kind-menu"
      class="border-border-subtle bg-popover text-popover-foreground fixed z-overlay min-w-36 rounded-md border p-1 shadow-md"
      :style="{ left: `${posX}px`, top: `${posY}px` }"
      role="menu"
    >
      <button
        type="button"
        role="menuitem"
        class="hover:bg-accent flex w-full rounded-sm px-2 py-1.5 text-left text-sm"
        @click="pick('event')"
      >
        {{ t('app.calendar.createKind.event') }}
      </button>
      <button
        type="button"
        role="menuitem"
        class="hover:bg-accent flex w-full rounded-sm px-2 py-1.5 text-left text-sm"
        @click="pick('task')"
      >
        {{ t('app.calendar.createKind.task') }}
      </button>
    </div>
  </Teleport>
</template>
