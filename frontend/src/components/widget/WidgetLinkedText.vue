<script setup lang="ts">
import { computed } from 'vue'

import { parseLinkedText } from '@/lib/linkedText'

const props = defineProps<{
  text: string | null | undefined
}>()

const segments = computed(() => parseLinkedText(props.text ?? ''))
</script>

<template>
  <span class="min-w-0">
    <template v-for="(segment, index) in segments" :key="`${segment.kind}:${index}:${segment.text}`">
      <span
        v-if="segment.kind === 'tag' || segment.kind === 'mention'"
        class="text-brand bg-brand/10 rounded px-1 font-medium"
      >{{ segment.text }}</span>
      <span v-else>{{ segment.text }}</span>
    </template>
  </span>
</template>
