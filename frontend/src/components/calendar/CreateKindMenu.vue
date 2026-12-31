<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { useMenuPosition } from '@/composables/useMenuPosition'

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
const { menuRef, menuStyle } = useMenuPosition(open, props)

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
    <Transition name="menu-backdrop">
      <div
        v-if="open"
        class="fixed inset-0 z-overlay duration-base"
        data-testid="create-kind-menu-backdrop"
        :style="{ pointerEvents: open ? 'auto' : 'none' }"
        @click="onDismiss"
        @contextmenu.prevent="onDismiss"
      />
    </Transition>
    <Transition name="menu-surface">
      <div
        v-if="open"
        ref="menuRef"
        data-testid="create-kind-menu"
        class="border-border-subtle bg-popover text-popover-foreground fixed z-overlay min-w-36 rounded-md border p-1 shadow-md duration-base"
        :style="menuStyle"
        role="menu"
      >
        <button type="button" role="menuitem" class="menu-action" @click="pick('event')">
          {{ t('app.calendar.createKind.event') }}
        </button>
        <button type="button" role="menuitem" class="menu-action" @click="pick('task')">
          {{ t('app.calendar.createKind.task') }}
        </button>
      </div>
    </Transition>
  </Teleport>
</template>
