<script setup lang="ts">
import PlaceholderView from '@/components/ui/PlaceholderView.vue'
</script>

<template>
  <PlaceholderView
    title="回收站"
    phase="Phase 8"
    plan-doc="docs/plan/phase-08-user-web-ui.md"
    summary="所有资源都是软删除，删除后在保留窗口内可从这里恢复。恢复会生成一个新的历史版本，而不是修改历史。"
    :items="['按类型分组的已删除资源', '一键恢复', '显示删除时间与来源']"
  />
</template>
