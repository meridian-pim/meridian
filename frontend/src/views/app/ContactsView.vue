<script setup lang="ts">
import PlaceholderView from '@/components/ui/PlaceholderView.vue'
</script>

<template>
  <PlaceholderView
    title="联系人"
    phase="Phase 8"
    plan-doc="docs/plan/phase-08-user-web-ui.md"
    summary="左列表 + 右详情。目标是比 Bonds 更简单：姓名 + 一个电话就能保存，其余字段按需展开。"
    :items="[
      '列表：按姓名分组、字母索引、搜索、标签筛选',
      '多值字段增删（电话、邮箱、地址、纪念日）',
      '+ 添加字段：自由填写字段名与内容',
      '未知 vCard 字段以「其它信息（只读）」展示，不隐藏也不丢弃',
      '重要日期可跳转到日历',
      '历史版本',
    ]"
  />
</template>
