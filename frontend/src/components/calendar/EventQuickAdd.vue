<script setup lang="ts">
import { nextTick, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { Button } from '@/components/ui/button'
import SmartTextInput from '@/components/form/SmartTextInput.vue'
import { normalizeTagName } from '@/lib/tags'
import type { EventTimePreset } from './eventTimePresets'

const title = defineModel<string>({ default: '' })
const tags = defineModel<string[]>('tags', { default: () => [] })

defineProps<{
  submitting?: boolean
  activeTimePreset?: EventTimePreset | null
}>()

const emit = defineEmits<{
  save: []
  more: []
  timePreset: [value: EventTimePreset]
  tag: [name: string]
}>()

const { t } = useI18n()
const inputRef = ref<{ focus: () => void } | null>(null)

function removeTag(name: string): void {
  const normalized = normalizeTagName(name)
  tags.value = tags.value.filter((item) => normalizeTagName(item) !== normalized)
}

onMounted(async () => {
  await nextTick()
  inputRef.value?.focus()
})
</script>

<template>
  <form class="flex flex-col gap-3" @submit.prevent="emit('save')">
    <SmartTextInput
      ref="inputRef"
      v-model="title"
      :selected-tags="tags"
      show-selected-tags
      :placeholder="t('app.calendar.quickAdd.placeholder')"
      :aria-label="t('app.calendar.quickAdd.placeholder')"
      @tag="emit('tag', $event)"
      @remove-tag="removeTag"
    />
    <div class="flex flex-wrap items-center gap-1" :aria-label="t('app.calendar.editor.commonTimes')">
      <Button
        type="button"
        :variant="activeTimePreset === 'todayMorning' ? 'secondary' : 'ghost'"
        size="xs"
        :aria-pressed="activeTimePreset === 'todayMorning'"
        @click="emit('timePreset', 'todayMorning')"
      >
        {{ t('app.calendar.editor.todayMorning') }}
      </Button>
      <Button
        type="button"
        :variant="activeTimePreset === 'todayAfternoon' ? 'secondary' : 'ghost'"
        size="xs"
        :aria-pressed="activeTimePreset === 'todayAfternoon'"
        @click="emit('timePreset', 'todayAfternoon')"
      >
        {{ t('app.calendar.editor.todayAfternoon') }}
      </Button>
      <Button
        type="button"
        :variant="activeTimePreset === 'tomorrowMorning' ? 'secondary' : 'ghost'"
        size="xs"
        :aria-pressed="activeTimePreset === 'tomorrowMorning'"
        @click="emit('timePreset', 'tomorrowMorning')"
      >
        {{ t('app.calendar.editor.tomorrowMorning') }}
      </Button>
      <Button
        type="button"
        :variant="activeTimePreset === 'tomorrowAfternoon' ? 'secondary' : 'ghost'"
        size="xs"
        :aria-pressed="activeTimePreset === 'tomorrowAfternoon'"
        @click="emit('timePreset', 'tomorrowAfternoon')"
      >
        {{ t('app.calendar.editor.tomorrowAfternoon') }}
      </Button>
    </div>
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
