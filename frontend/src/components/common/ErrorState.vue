<script setup lang="ts">
import { useI18n } from 'vue-i18n'

import { Button } from '@/components/ui/button'

defineProps<{
  /** API 层已归一化、按当前界面语言生成的错误信息。 */
  message: string
}>()

const emit = defineEmits<{
  retry: []
}>()

const { t } = useI18n()
</script>

<template>
  <div class="flex flex-col items-center justify-center gap-4 px-6 py-12 text-center" role="alert">
    <p class="text-danger text-sm">{{ message }}</p>
    <Button type="button" variant="outline" @click="emit('retry')">
      {{ t('common.action.retry') }}
    </Button>
  </div>
</template>
