<script setup lang="ts">
import { Input } from '@/components/ui/input'

import { applyHex, PRESETS } from './calendarManage'

defineProps<{ color: string | null }>()
const emit = defineEmits<{ select: [color: string | null] }>()
</script>

<template>
  <div class="flex flex-wrap gap-1.5">
    <button
      v-for="preset in PRESETS"
      :key="preset"
      type="button"
      class="border-border-subtle size-6 rounded-sm border"
      :style="{ backgroundColor: preset }"
      :aria-label="preset"
      data-testid="calendar-color-preset"
      @click="emit('select', preset)"
    />
  </div>
  <Input
    class="mt-3 h-8 font-mono text-xs"
    :model-value="color ?? ''"
    placeholder="#RRGGBB"
    @change="
      applyHex(($event.target as HTMLInputElement | null)?.value ?? '', (value) =>
        emit('select', value),
      )
    "
  />
</template>
