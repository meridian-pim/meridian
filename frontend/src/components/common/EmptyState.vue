<script setup lang="ts">
import type { Component } from 'vue'
import type { RouteLocationRaw } from 'vue-router'

import { Button } from '@/components/ui/button'
import { Kbd } from '@/components/ui/kbd'

defineProps<{
  /** 为什么是空的。不要写「无数据」。 */
  description: string
  actionLabel?: string
  actionTo?: RouteLocationRaw
  /** 可选图标，最多一个，size-8 muted。 */
  icon?: Component
  kbd?: string
  /** 搜索无结果时回显检索词，并提示语法。 */
  searchQuery?: string
  searchSyntax?: string
}>()

const emit = defineEmits<{
  action: []
}>()
</script>

<template>
  <div class="flex flex-col items-center justify-center gap-4 px-6 py-12 text-center">
    <component :is="icon" v-if="icon" class="text-content-muted size-8" />
    <p class="text-content text-sm">{{ description }}</p>
    <p v-if="searchQuery" class="text-content-muted text-xs">{{ searchQuery }}</p>
    <p v-if="searchSyntax" class="text-content-muted text-xs">{{ searchSyntax }}</p>
    <Button v-if="actionTo" as-child>
      <RouterLink :to="actionTo">{{ actionLabel }}</RouterLink>
    </Button>
    <Button v-else-if="actionLabel" type="button" @click="emit('action')">{{ actionLabel }}</Button>
    <Kbd v-if="kbd">{{ kbd }}</Kbd>
  </div>
</template>
