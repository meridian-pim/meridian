<script setup lang="ts">
/**
 * Widget 主视图。目标布局（见 README 第二十六节）：
 *
 *   ┌───────────────────────────┐
 *   │ Mon Aug 17          10:45 │  ← WidgetLayout 提供
 *   ├───────────────────────────┤
 *   │ 09:00  Math               │
 *   │ 13:30  Meeting            │
 *   ├───────────────────────────┤
 *   │ □ Finish AMC practice     │
 *   ├───────────────────────────┤
 *   │ 🎂 Alice · Tomorrow       │
 *   └───────────────────────────┘
 *
 * 数据来自一个聚合端点 GET /api/v1/widget/today —— 小窗口不发三个请求。
 * 实现见 docs/plan/phase-10-widget.md。
 */
import { computed } from 'vue'
import { useRoute } from 'vue-router'

const route = useRoute()

const sections = computed(() => {
  const raw = route.query.sections
  if (typeof raw !== 'string') return ['events', 'tasks', 'dates']
  return raw.split(',').filter(Boolean)
})
</script>

<template>
  <div class="divide-border-subtle divide-y">
    <section v-if="sections.includes('events')" class="px-3 py-2">
      <p class="text-content-muted text-[11px] tracking-wide uppercase">今日日程</p>
      <p class="text-content-muted mt-1 text-xs">Phase 10 接入</p>
    </section>

    <section v-if="sections.includes('tasks')" class="px-3 py-2">
      <p class="text-content-muted text-[11px] tracking-wide uppercase">今日待办</p>
      <p class="text-content-muted mt-1 text-xs">Phase 10 接入</p>
    </section>

    <section v-if="sections.includes('dates')" class="px-3 py-2">
      <p class="text-content-muted text-[11px] tracking-wide uppercase">重要日期</p>
      <p class="text-content-muted mt-1 text-xs">Phase 10 接入</p>
    </section>
  </div>
</template>
