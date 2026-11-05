<script setup lang="ts">
import { useI18n } from 'vue-i18n'

import { Skeleton } from '@/components/ui/skeleton'

withDefaults(
  defineProps<{
    columns?: number
    rows?: number
  }>(),
  { columns: 4, rows: 8 },
)

const { t } = useI18n()
</script>

<template>
  <div
    class="animate-in fade-in-0 slide-in-from-bottom-1 duration-base w-full"
    aria-busy="true"
    :aria-label="t('common.loading')"
  >
    <div class="bg-surface-sunken sticky top-0 flex h-10 items-center gap-4 px-2">
      <Skeleton v-for="col in columns" :key="`h-${col}`" class="h-3 flex-1" />
    </div>
    <div v-for="row in rows" :key="row" class="flex h-10 items-center gap-4 border-b px-2">
      <Skeleton v-for="col in columns" :key="`${row}-${col}`" class="h-3 flex-1" />
    </div>
  </div>
</template>
