<script setup lang="ts">
import { TriangleAlert } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()
</script>

<template>
  <aside
    class="bg-warning/15 text-content border-border-subtle flex h-9 shrink-0 items-center gap-2 border-b px-2"
    :aria-label="t('app.automations.warningTitle')"
  >
    <TriangleAlert class="text-warning size-4 shrink-0" aria-hidden="true" />
    <p class="min-w-0 truncate text-xs">
      {{ t('app.automations.shellWarning') }}
    </p>
  </aside>
</template>
