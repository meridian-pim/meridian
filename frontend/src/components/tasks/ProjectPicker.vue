<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useProjectCatalog } from './projectCatalog'

const model = defineModel<number | null>()
defineProps<{ filter?: boolean; disabled?: boolean }>()
const { t } = useI18n()
const { query, path, label } = useProjectCatalog()
const projects = computed(() => query.data.value?.projects ?? [])
const selected = computed(() => projects.value.find((p) => p.id === model.value))
</script>
<template>
  <select
    class="bg-background text-foreground min-w-0 truncate rounded-md border px-2 text-sm"
    :class="filter ? 'h-8 w-32 max-w-full' : 'h-9 w-full'"
    :aria-label="t(filter ? 'app.tasks.org.filter' : 'app.tasks.org.project')"
    :title="selected ? label(selected) : undefined"
    :value="model ?? ''"
    :disabled="disabled || (!query.data.value && !model)"
    @change="model = Number(($event.target as HTMLSelectElement).value) || null"
  >
    <option value="">
      {{
        t(
          query.isError.value && !model
            ? 'app.tasks.org.unavailable'
            : filter
              ? 'app.tasks.org.all'
              : 'app.tasks.org.none',
        )
      }}
    </option>
    <option v-if="model && !selected" :value="model" disabled>#{{ model }}</option>
    <option v-for="p in projects" :key="p.id" :value="p.id">
      {{ p.name
      }}{{
        p.parent_id
          ? ' · ' +
            path(p.parent_id)
              .map((i) => i.name)
              .join(' / ')
          : ''
      }}
    </option>
  </select>
</template>
