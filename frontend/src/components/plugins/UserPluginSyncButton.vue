<script setup lang="ts">
import { useI18n } from 'vue-i18n'

import { Button } from '@/components/ui/button'
import { Spinner } from '@/components/ui/spinner'

defineProps<{
  pluginName: string
  disabled: boolean
  syncing: boolean
}>()

const emit = defineEmits<{ sync: [] }>()
const { t } = useI18n()
</script>

<template>
  <Button
    type="button"
    size="sm"
    variant="outline"
    :disabled="disabled"
    :aria-busy="syncing"
    :aria-label="t('app.settings.plugins.syncFor', { name: pluginName })"
    @click="emit('sync')"
  >
    <Spinner v-if="syncing" data-icon="inline-start" />
    {{ t(syncing ? 'app.settings.plugins.syncing' : 'app.settings.plugins.sync') }}
  </Button>
</template>
