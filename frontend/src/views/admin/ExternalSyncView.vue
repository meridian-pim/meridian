<script setup lang="ts">
import PlaceholderView from '@/components/ui/PlaceholderView.vue'
</script>

<template>
  <PlaceholderView
    title="外部同步"
    phase="Phase 6 / 9"
    plan-doc="docs/plan/phase-06-external-sync.md"
    summary="配置外部 CalDAV 源，单向聚合进本系统。外部日历在所有入口均为只读。"
    :items="[
      '同步源列表：上次同步、上次成功、连续失败次数',
      '添加源：保存前先做连接测试',
      '远端集合列表，可单独开关',
      '手动触发同步并查看结果',
      '错误详情与同步历史计数',
    ]"
  />
</template>
