<script setup lang="ts">
import { useI18n } from 'vue-i18n'

const { t } = useI18n()
</script>

<template>
  <a
    href="#main-content"
    class="bg-brand text-brand-contrast sr-only z-toast rounded-md px-3 py-2 text-sm font-medium focus:not-sr-only focus:absolute focus:top-[max(0.5rem,var(--safe-top))] focus:left-2"
  >
    {{ t('common.skipToContent') }}
  </a>
</template>
