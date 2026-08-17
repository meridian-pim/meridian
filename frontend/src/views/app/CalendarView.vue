<script setup lang="ts">
import PlaceholderView from '@/components/ui/PlaceholderView.vue'
</script>

<template>
  <PlaceholderView
    title="日历"
    phase="Phase 8"
    plan-doc="docs/plan/phase-08-user-web-ui.md"
    summary="月 / 周 / 日 / Agenda 四种视图，多日历叠加显示。视图与日期走 query string，链接可分享。"
    :items="[
      '月视图：跨天事件条、超出折叠为 +N',
      '周视图：时间轴、当前时间线、全天区、重叠事件并排',
      '日视图与 Agenda 视图',
      '拖拽移动事件、拖拽边缘改时长',
      '重复事件编辑范围：仅此次 / 此次及以后 / 全部',
      '提醒、标签、历史版本抽屉',
      '只读日历（外部 / 系统生成）不可编辑且有视觉区分',
    ]"
  />
</template>
