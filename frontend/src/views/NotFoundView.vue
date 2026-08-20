<script setup lang="ts">
import { useI18n } from 'vue-i18n'

const { t } = useI18n()
</script>

<template>
  <div class="bg-surface flex h-dvh flex-col items-center justify-center gap-4">
    <p class="text-content-muted text-sm">{{ t('common.error.notFound') }}</p>
    <RouterLink :to="{ name: 'app-overview' }" class="text-brand text-sm hover:underline">
      {{ t('common.action.backToApp') }}
    </RouterLink>
  </div>
</template>
