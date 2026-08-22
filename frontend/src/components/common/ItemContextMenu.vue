<script setup lang="ts">
import { useSlots } from 'vue'
import { useI18n } from 'vue-i18n'

import {
  ContextMenu,
  ContextMenuContent,
  ContextMenuItem,
  ContextMenuSeparator,
  ContextMenuTrigger,
} from '@/components/ui/context-menu'

withDefaults(
  defineProps<{
    canEdit?: boolean
    canDelete?: boolean
    hasHistory?: boolean
    x?: number
    y?: number
  }>(),
  { canEdit: true, canDelete: true, hasHistory: false, x: 0, y: 0 },
)

const open = defineModel<boolean>('open')
const emit = defineEmits<{
  details: []
  edit: []
  delete: []
  history: []
}>()
const { t } = useI18n()
const slots = useSlots()

function pick(action: 'details' | 'edit' | 'delete' | 'history'): void {
  open.value = false
  if (action === 'details') emit('details')
  else if (action === 'edit') emit('edit')
  else if (action === 'delete') emit('delete')
  else emit('history')
}
</script>

<template>
  <ContextMenu v-if="slots.default">
    <ContextMenuTrigger as-child>
      <slot />
    </ContextMenuTrigger>
    <ContextMenuContent>
      <ContextMenuItem @select="emit('details')">{{ t('common.action.details') }}</ContextMenuItem>
      <ContextMenuItem :disabled="!canEdit" @select="emit('edit')">
        {{ t('common.action.edit') }}
      </ContextMenuItem>
      <ContextMenuItem v-if="hasHistory" @select="emit('history')">
        {{ t('common.action.history') }}
      </ContextMenuItem>
      <ContextMenuItem :disabled="!canDelete" variant="destructive" @select="emit('delete')">
        {{ t('common.action.delete') }}
      </ContextMenuItem>
      <template v-if="$slots.extra">
        <ContextMenuSeparator />
        <slot name="extra" />
      </template>
    </ContextMenuContent>
  </ContextMenu>
  <Teleport v-else-if="open" to="body">
    <div
      class="fixed inset-0 z-50"
      @click="open = false"
      @contextmenu.prevent="open = false"
    >
      <div
        class="bg-popover text-popover-foreground absolute min-w-32 rounded-md border p-1 shadow-md"
        role="menu"
        :style="{ left: `${x}px`, top: `${y}px` }"
        @click.stop
      >
        <button
          type="button"
          class="hover:bg-accent flex w-full rounded-sm px-2 py-1.5 text-left text-sm"
          @click="pick('details')"
        >
          {{ t('common.action.details') }}
        </button>
        <button
          type="button"
          class="hover:bg-accent flex w-full rounded-sm px-2 py-1.5 text-left text-sm disabled:opacity-50"
          :disabled="!canEdit"
          @click="pick('edit')"
        >
          {{ t('common.action.edit') }}
        </button>
        <button
          v-if="hasHistory"
          type="button"
          class="hover:bg-accent flex w-full rounded-sm px-2 py-1.5 text-left text-sm"
          @click="pick('history')"
        >
          {{ t('common.action.history') }}
        </button>
        <button
          type="button"
          class="hover:bg-accent text-destructive flex w-full rounded-sm px-2 py-1.5 text-left text-sm disabled:opacity-50"
          :disabled="!canDelete"
          @click="pick('delete')"
        >
          {{ t('common.action.delete') }}
        </button>
        <slot name="extra" />
      </div>
    </div>
  </Teleport>
</template>
