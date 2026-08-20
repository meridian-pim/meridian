<script setup lang="ts">
import { nextTick, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'

const title = defineModel<string>({ default: '' })

defineProps<{
  submitting?: boolean
}>()

const emit = defineEmits<{
  save: []
  more: []
}>()

const { t } = useI18n()
const inputRef = ref<{ $el?: HTMLInputElement } | HTMLInputElement | null>(null)

onMounted(async () => {
  await nextTick()
  const el = inputRef.value
  const node = el && '$el' in el ? el.$el : el
  if (node instanceof HTMLInputElement) node.focus()
})

function onEnter(event: KeyboardEvent): void {
  if (event.isComposing) return
  event.preventDefault()
  emit('save')
}
</script>

<template>
  <form class="flex flex-col gap-3" @submit.prevent="emit('save')">
    <Input
      ref="inputRef"
      v-model="title"
      :placeholder="t('app.calendar.quickAdd.placeholder')"
      :aria-label="t('app.calendar.quickAdd.placeholder')"
      @keydown.enter="onEnter"
    />
    <div class="flex justify-end gap-2">
      <Button type="button" variant="ghost" size="sm" @click="emit('more')">
        {{ t('app.calendar.quickAdd.more') }}
      </Button>
      <Button type="submit" size="sm" :disabled="submitting">
        {{ t('app.calendar.quickAdd.save') }}
      </Button>
    </div>
  </form>
</template>
