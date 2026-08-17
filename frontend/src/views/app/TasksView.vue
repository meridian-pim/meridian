<script setup lang="ts">
import PlaceholderView from '@/components/ui/PlaceholderView.vue'
</script>

<template>
  <PlaceholderView
    title="待办"
    phase="Phase 8"
    plan-doc="docs/plan/phase-08-user-web-ui.md"
    summary="Today / Upcoming / All / Completed 四个预设视图，底层是 CalDAV 的 VTODO。"
    :items="[
      '四个预设视图',
      '筛选：标签、状态、优先级、日期范围',
      '列表项直接勾选完成（乐观更新）',
      '快速添加：支持 #tag 与自然日期',
      '逾期任务视觉突出',
    ]"
  />
</template>
