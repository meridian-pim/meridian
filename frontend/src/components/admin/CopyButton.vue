<script setup lang="ts">
import { Copy } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import { copyText } from '@/components/admin/copy'
import { Button } from '@/components/ui/button'
import { useToast } from '@/composables/useToast'

const props = defineProps<{
  value: string
  label: string
}>()

const { t } = useI18n()
const toasts = useToast()

async function onCopy(): Promise<void> {
  if (await copyText(props.value)) toasts.success(t('admin.action.copied'))
}
</script>

<template>
  <Button type="button" variant="outline" size="xs" :aria-label="label" @click="onCopy">
    <Copy class="size-3" />
    {{ label }}
  </Button>
</template>
