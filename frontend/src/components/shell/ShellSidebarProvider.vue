<script setup lang="ts">
/**
 * shadcn SidebarProvider 自带 Ctrl+B，且不管输入框焦点。
 * 我们不能改 `components/ui/**`，所以外壳用这一份：同一套 context，
 * 快捷键交给 useHotkeys，折叠状态走 Pinia + localStorage（不是 cookie）。
 */
import type { HTMLAttributes, Ref } from 'vue'
import { TooltipProvider } from 'reka-ui'
import { useMediaQuery, useVModel } from '@vueuse/core'
import { computed, ref, watch } from 'vue'

import { cn } from '@/lib/utils'
import {
  provideSidebarContext,
  SIDEBAR_WIDTH,
  SIDEBAR_WIDTH_ICON,
} from '@/components/ui/sidebar/utils'

const props = withDefaults(
  defineProps<{
    defaultOpen?: boolean
    open?: boolean
    class?: HTMLAttributes['class']
  }>(),
  {
    defaultOpen: true,
    open: undefined,
  },
)

const emits = defineEmits<{
  'update:open': [open: boolean]
}>()

/** Tailwind `md` 是 min-width: 768px，所以手机是 <768 → max-width: 767px。 */
const isMobile = useMediaQuery('(max-width: 767px)')
const openMobile = ref(false)

const open = useVModel(props, 'open', emits, {
  defaultValue: props.defaultOpen ?? true,
  passive: (props.open === undefined) as false,
}) as Ref<boolean>

function setOpen(value: boolean): void {
  open.value = value
}

function setOpenMobile(value: boolean): void {
  openMobile.value = value
}

function toggleSidebar(): void {
  if (isMobile.value) {
    setOpenMobile(!openMobile.value)
    return
  }
  setOpen(!open.value)
}

watch(isMobile, (mobile) => {
  if (!mobile) setOpenMobile(false)
})

const state = computed(() => (open.value ? 'expanded' : 'collapsed'))

provideSidebarContext({
  state,
  open,
  setOpen,
  isMobile,
  openMobile,
  setOpenMobile,
  toggleSidebar,
})
</script>

<template>
  <TooltipProvider :delay-duration="0">
    <div
      data-slot="sidebar-wrapper"
      :style="{
        '--sidebar-width': SIDEBAR_WIDTH,
        '--sidebar-width-icon': SIDEBAR_WIDTH_ICON,
      }"
      :class="cn('group/sidebar-wrapper flex min-h-0 min-w-0 w-full flex-1', props.class)"
      v-bind="$attrs"
    >
      <slot />
    </div>
  </TooltipProvider>
</template>
