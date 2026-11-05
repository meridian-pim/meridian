<script setup lang="ts">
import { useI18n } from 'vue-i18n'

import { Skeleton } from '@/components/ui/skeleton'

withDefaults(
  defineProps<{
    /** 行数。默认 8，与常见列表密度一致，避免加载完跳版。 */
    rows?: number
  }>(),
  { rows: 8 },
)

const { t } = useI18n()
</script>

<template>
  <div
    class="animate-in fade-in-0 slide-in-from-bottom-1 duration-base flex flex-col"
    aria-busy="true"
    :aria-label="t('common.loading')"
  >
    <div v-for="index in rows" :key="index" class="flex h-10 items-center gap-3 px-4">
      <Skeleton class="size-4 shrink-0 rounded-full" />
      <Skeleton class="h-3 w-1/3" />
      <Skeleton class="ml-auto h-3 w-16" />
    </div>
  </div>
</template>
