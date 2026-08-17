<script setup lang="ts">
import PlaceholderView from '@/components/ui/PlaceholderView.vue'
</script>

<template>
  <PlaceholderView
    title="全局历史"
    phase="Phase 9"
    plan-doc="docs/plan/phase-09-admin-web-ui.md"
    summary="所有资源的修改记录，可按来源追溯到底是哪个入口改的：dav / compat / rest / mcp / sync / job。"
    :items="[
      '全局修改记录，按来源、类型、时间、操作者筛选',
      '删除记录（等价于全局回收站）',
      '从这里恢复任意资源的任意版本',
      'audit_log：登录、鉴权失败、凭证签发与吊销',
    ]"
  />
</template>
