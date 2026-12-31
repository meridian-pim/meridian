<script setup lang="ts">
import { useI18n } from 'vue-i18n'

import { Button } from '@/components/ui/button'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'

const props = withDefaults(
  defineProps<{
    title: string
    active?: boolean
    canClear?: boolean
    applyDisabled?: boolean
    contentClass?: string
  }>(),
  { active: false, canClear: false, contentClass: '' },
)

const open = defineModel<boolean>('open', { default: false })
const emit = defineEmits<{
  apply: []
  cancel: []
  clear: []
}>()

const { t } = useI18n()

function cancel(): void {
  emit('cancel')
  open.value = false
}

function apply(): void {
  emit('apply')
  open.value = false
}

function clear(): void {
  emit('clear')
}
</script>

<template>
  <Popover v-model:open="open">
    <PopoverTrigger as-child>
      <slot name="trigger" :active="props.active" />
    </PopoverTrigger>
    <PopoverContent
      align="end"
      :class="[
        'flex max-h-[min(78dvh,42rem)] w-[min(26rem,calc(100vw-1.5rem))] flex-col gap-3 p-0',
        props.contentClass,
      ]"
      @escape-key-down="cancel"
    >
      <div class="shrink-0 border-b px-4 py-3">
        <h2 class="text-sm font-semibold">{{ title }}</h2>
      </div>
      <div class="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4">
        <slot />
      </div>
      <div class="flex shrink-0 items-center justify-between gap-2 border-t px-4 py-3">
        <Button v-if="canClear" type="button" size="sm" variant="ghost" @click="clear">
          {{ t('common.action.clear') }}
        </Button>
        <span v-else />
        <div class="flex gap-2">
          <Button type="button" size="sm" variant="outline" @click="cancel">
            {{ t('common.action.cancel') }}
          </Button>
          <Button type="button" size="sm" :disabled="applyDisabled" @click="apply">
            {{ t('common.action.done') }}
          </Button>
        </div>
      </div>
    </PopoverContent>
  </Popover>
</template>
