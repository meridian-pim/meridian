<script setup lang="ts">
import PlaceholderView from '@/components/ui/PlaceholderView.vue'
</script>

<template>
  <PlaceholderView
    title="DAV 集合"
    phase="Phase 9"
    plan-doc="docs/plan/phase-09-admin-web-ui.md"
    summary="日历与通讯录集合的管理，以及每个集合的 Full / Compat 两个 DAV URL。"
    :items="[
      '集合列表：类型、来源、资源数、sync_seq',
      '完整 DAV URL（Full 与 Compat）可复制',
      '客户端访问情况与匹配到的 Client Profile',
      '单个资源查看器：raw ICS / raw vCard + ETag + 版本数',
      '手动触发 reindex',
    ]"
  />
</template>
