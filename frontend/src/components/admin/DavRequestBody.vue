<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { formatDavBody } from '@/components/admin/debug'

const props = defineProps<{
  body: string
  label: string
}>()

const { t } = useI18n()
const formatted = computed(() => formatDavBody(props.body))
</script>

<template>
  <section class="flex min-h-0 flex-col gap-2">
    <h3 class="text-content text-sm font-medium">{{ label }}</h3>
    <p v-if="formatted.truncated" class="text-warning text-xs" role="status">
      {{ t('admin.debug.bodyTruncated') }}
    </p>
    <p v-if="formatted.empty" class="text-content-muted text-xs">{{ t('admin.debug.bodyEmpty') }}</p>
    <pre
      v-else
      class="bg-surface-sunken text-content max-h-80 overflow-auto rounded-md p-3 font-mono text-xs whitespace-pre-wrap break-all"
    >{{ formatted.display }}</pre>
  </section>
</template>
