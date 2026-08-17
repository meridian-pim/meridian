<script setup lang="ts">
import PlaceholderView from '@/components/ui/PlaceholderView.vue'
</script>

<template>
  <PlaceholderView
    title="全局搜索"
    phase="Phase 8"
    plan-doc="docs/plan/phase-08-user-web-ui.md"
    summary="同一个搜索框里搜 Event / Todo / Contact，后端与 MCP 共用同一个 Search Service。"
    :items="[
      '结果按类型分组，支持二次筛选',
      '搜索语法：#tag、before:、after:、is:done',
      '点击结果直达对应视图并高亮',
    ]"
  />
</template>
