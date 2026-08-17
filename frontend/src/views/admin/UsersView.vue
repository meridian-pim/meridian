<script setup lang="ts">
import PlaceholderView from '@/components/ui/PlaceholderView.vue'
</script>

<template>
  <PlaceholderView
    title="用户与凭证"
    phase="Phase 9"
    plan-doc="docs/plan/phase-09-admin-web-ui.md"
    summary="第一阶段只有一个用户，但保留完整结构。DAV 应用密码与 Web 登录密码分离，可单独吊销。"
    :items="[
      '用户列表、创建、编辑、停用',
      'DAV 应用密码：签发（明文只显示一次）、最后使用时间与 User-Agent、吊销',
      'MCP token 管理',
      '登录失败与限流记录',
    ]"
  />
</template>
