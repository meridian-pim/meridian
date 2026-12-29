<script setup lang="ts">
import { ref, type HTMLAttributes } from 'vue'
import { useElementSize } from '@vueuse/core'
import { cn } from '@/lib/utils'

const props = defineProps<{
  class?: HTMLAttributes['class']
}>()

// 仅在需要横滚时提供独立的键盘焦点，避免桌面表格增加空的 Tab 停靠点。
const viewport = ref<HTMLDivElement>()
const table = ref<HTMLTableElement>()
const { width: available } = useElementSize(viewport)
const { width: content } = useElementSize(table, undefined, { box: 'border-box' })
</script>

<template>
  <div
    ref="viewport"
    data-slot="table-container"
    :tabindex="content > available ? 0 : undefined"
    class="focus-visible:ring-ring relative w-full min-w-0 max-w-full overflow-auto overscroll-x-contain focus-visible:ring-2 focus-visible:ring-inset"
  >
    <table ref="table" data-slot="table" :class="cn('w-full caption-bottom text-sm', props.class)">
      <slot />
    </table>
  </div>
</template>
