<script setup lang="ts">
import PlaceholderView from '@/components/ui/PlaceholderView.vue'
</script>

<template>
  <PlaceholderView
    title="DAV 调试"
    phase="Phase 9"
    plan-doc="docs/plan/phase-09-admin-web-ui.md"
    summary="Apple 兼容性问题基本只能靠看真实请求解决。默认关闭（DAV_DEBUG_LOG=false）——
      请求体含日程与联系人全文，生产环境必须关掉。"
    :items="[
      'DAV 请求日志：方法、路径、Depth、状态码、耗时、User-Agent',
      '完整请求与响应 XML',
      'REPORT 的解析结果（服务器理解成了什么条件）',
      '当前 ETag 与 sync-token',
      '一键导出为 tests/fixtures/dav_requests/ 的回归样本',
    ]"
  />
</template>
