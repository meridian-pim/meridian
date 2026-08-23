<script setup lang="ts">
import { computed } from 'vue'

import { Badge } from '@/components/ui/badge'
import { useTagColors } from '@/composables/useTagColors'

const props = defineProps<{
  title: string
  when?: string
  color?: string | null
  tags?: string[]
  completed?: boolean
  overdue?: boolean
  badge?: string
}>()

defineEmits<{
  click: []
}>()

const { colorFor } = useTagColors()

const rowTags = computed(() =>
  (props.tags ?? []).slice(0, 2).map((name) => ({ name, color: colorFor(name) })),
)
</script>

<template>
  <li
    class="border-border-subtle border-b last:border-b-0"
    :class="overdue && !completed && 'border-l-warning bg-warning/15 border-l-2'"
  >
    <button
      type="button"
      class="flex min-h-10 w-full items-center gap-3 px-4 text-left"
      @click="$emit('click')"
    >
      <span
        class="size-2 shrink-0 rounded-full"
        :style="color ? { backgroundColor: color } : undefined"
      />
      <span v-if="when" class="text-content-muted shrink-0 text-xs tabular-nums">{{ when }}</span>
      <span
        class="text-content min-w-0 flex-1 truncate text-sm"
        :class="completed && 'text-content-muted line-through'"
        :title="title"
      >
        {{ title }}
      </span>
      <span
        v-for="tag in rowTags"
        :key="tag.name"
        class="max-w-16 shrink-0 truncate text-xs"
        :class="tag.color ? undefined : 'text-content-muted'"
        :style="tag.color ? { color: tag.color } : undefined"
        >#{{ tag.name }}</span
      >
      <Badge v-if="badge" variant="outline">{{ badge }}</Badge>
    </button>
  </li>
</template>
