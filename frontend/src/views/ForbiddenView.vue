<script setup lang="ts">
import { useI18n } from 'vue-i18n'

const { t } = useI18n()
</script>

<template>
  <div class="bg-surface flex h-dvh flex-col items-center justify-center gap-4 p-8">
    <h1 class="text-content text-xl font-semibold">{{ t('admin.forbidden.title') }}</h1>
    <p class="text-content-muted text-sm">{{ t('admin.forbidden.message') }}</p>
    <RouterLink :to="{ name: 'app-overview' }" class="text-brand text-sm hover:underline">
      {{ t('common.action.backToApp') }}
    </RouterLink>
  </div>
</template>
