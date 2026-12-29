<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{ text: string; query: string }>()

// 按字面量分段，保留来源文本。查询和摘要均只进入 Vue 文本节点。
const parts = computed(() => {
  const term = props.query.trim()
  if (!term) return [props.text]
  const literal = term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  // 捕获组让 split 把命中的原文保留在奇数位，大小写与原始摘要一致。
  return props.text.split(new RegExp('(' + literal + ')', 'iu'))
})
</script>

<template>
  <span class="text-content-muted hidden max-w-64 truncate text-xs md:block">
    <template v-for="(part, index) in parts" :key="index">
      <mark v-if="index % 2" class="bg-brand/15 text-content">{{ part }}</mark>
      <template v-else>{{ part }}</template>
    </template>
  </span>
</template>
