<script setup lang="ts">
import PlaceholderView from '@/components/ui/PlaceholderView.vue'
</script>

<template>
  <PlaceholderView
    title="今日总览"
    phase="Phase 8"
    plan-doc="docs/plan/phase-08-user-web-ui.md"
    summary="今日日程、下一项日程、今日待办与即将到来的重要日期的聚合入口。"
    :items="['今日日程列表', '下一项日程高亮', '今日待办（可直接勾选）', '未来 7 天生日与纪念日']"
  />
</template>
