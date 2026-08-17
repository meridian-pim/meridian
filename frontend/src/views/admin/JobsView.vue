<script setup lang="ts">
import PlaceholderView from '@/components/ui/PlaceholderView.vue'
</script>

<template>
  <PlaceholderView
    title="后台任务"
    phase="Phase 9"
    plan-doc="docs/plan/phase-09-admin-web-ui.md"
    summary="进程内 APScheduler 的调度情况。第一阶段单 worker，避免任务重复执行。"
    :items="[
      '外部 CalDAV 增量同步',
      'Important Dates 重算与每日对账',
      'occurrence 展开窗口滚动',
      'tombstone 与同步日志清理',
    ]"
  />
</template>
