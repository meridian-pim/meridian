<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useProjectCatalog } from '@/components/tasks/projectCatalog'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
const props = defineProps<{ value: string; disabled?: boolean; label: string }>()
const emit = defineEmits<{ draft: [value: string] }>()
const { t } = useI18n()
const { query, label: projectLabel } = useProjectCatalog()
const chosen = computed(() => new Set(props.value.split(',').filter(Boolean)))
const availableChosen = computed(() => {
  const available = new Set(query.data.value?.projects.map((p) => String(p.id)))
  return [...chosen.value].filter((id) => available.has(id))
})
function toggle(id: string) {
  const next = new Set(chosen.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  emit('draft', [...next].join(','))
}
</script>
<template>
  <fieldset class="min-w-0 space-y-2 border-b pb-3 text-sm">
    <legend class="font-medium">{{ label }}</legend>
    <p v-if="query.isPending.value">{{ t('common.loading') }}</p>
    <p v-else-if="query.isError.value" role="alert">{{ t('app.tasks.org.unavailable') }}</p>
    <p v-else-if="!query.data.value?.projects.length">{{ t('app.projectPage.noProjects') }}</p>
    <Button
      v-if="
        query.isSuccess.value && !query.isFetching.value && chosen.size > availableChosen.length
      "
      type="button"
      variant="outline"
      size="sm"
      :disabled="disabled"
      @click="emit('draft', availableChosen.join(','))"
    >
      {{ t('app.projectPage.clearMissing', { count: chosen.size - availableChosen.length }) }}
    </Button>
    <div class="grid max-h-56 overflow-y-auto sm:grid-cols-2">
      <label
        v-for="p in query.data.value?.projects"
        :key="p.id"
        class="flex min-h-10 min-w-0 items-center gap-2 px-1"
      >
        <Checkbox
          :model-value="chosen.has(String(p.id))"
          :disabled="disabled || (chosen.size >= 50 && !chosen.has(String(p.id)))"
          @update:model-value="toggle(String(p.id))"
        />
        <span class="truncate" :title="projectLabel(p)">{{ projectLabel(p) }}</span>
      </label>
    </div>
  </fieldset>
</template>
