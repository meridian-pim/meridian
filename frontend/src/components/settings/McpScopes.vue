<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { fetchMcpPermissions } from '@/api/meCredentials'
import { Checkbox } from '@/components/ui/checkbox'
import { readOnly } from '@/lib/offlineAccess'

const selection = defineModel<string[]>({ required: true })
const emit = defineEmits<{ ready: [] }>()
const { t } = useI18n()
const plugins = ref<Record<string, string>>({})
const failed = ref(false)
const stale = ref(false)
const categories = [
  'preferences',
  'calendars',
  'events',
  'tasks',
  'contacts',
  'comments',
  'projects',
  'time',
  'tags',
  'trash',
  'search',
]
const groups = computed(() => [...new Set(Object.values(plugins.value))])

onMounted(async () => {
  try {
    plugins.value = await fetchMcpPermissions()
    const valid = selection.value.filter(
      (s) => !s.startsWith('plugin:') || groups.value.includes(s),
    )
    stale.value = valid.length !== selection.value.length
    selection.value = valid
    emit('ready')
  } catch {
    failed.value = true
  }
})

function toggle(scope: string, checked: boolean | 'indeterminate') {
  const next = new Set(selection.value)
  const paired = (from: string, to: string) =>
    scope.startsWith('plugin:') && scope.split(':')[2] === from
      ? scope.replace(':' + from + ':', ':' + to + ':')
      : undefined
  if (checked === true) {
    next.add(scope)
    const read = paired('toggle', 'status') ?? paired('configure', 'options')
    if (read) next.add(read)
    if (scope.endsWith('.write')) next.add(scope.replace('.write', '.read'))
  } else {
    next.delete(scope)
    const write = paired('status', 'toggle') ?? paired('options', 'configure')
    if (write) next.delete(write)
    if (scope.endsWith('.read')) next.delete(scope.replace('.read', '.write'))
  }
  selection.value = [...next]
}
</script>

<template>
  <fieldset class="grid min-w-0 gap-2 text-sm" :disabled="readOnly">
    <legend class="mb-2 font-medium">{{ t('app.settings.credentials.scopes') }}</legend>
    <div
      v-for="category in categories"
      :key="category"
      class="grid grid-cols-[1fr_5rem_5rem] gap-1"
    >
      <span>{{ t('app.settings.credentials.mcpAccess.' + category) }}</span>
      <label
        v-for="mode in ['calendars', 'trash', 'search'].includes(category)
          ? ['read']
          : ['read', 'write']"
        :key="mode"
        class="inline-flex items-center gap-2"
      >
        <Checkbox
          :aria-label="
            t('app.settings.credentials.mcpAccess.' + category) +
            ' ' +
            t('app.settings.credentials.mcpAccess.' + mode)
          "
          :model-value="selection.includes(category + '.' + mode)"
          @update:model-value="toggle(category + '.' + mode, $event)"
        />
        {{ t('app.settings.credentials.mcpAccess.' + mode) }}
      </label>
    </div>
    <p class="text-content-muted text-xs">{{ t('app.settings.credentials.mcpAccess.hint') }}</p>
    <p v-if="failed" class="text-danger">{{ t('common.error.generic') }}</p>
    <p v-if="stale" class="text-content-muted">
      {{ t('app.settings.credentials.mcpAccess.stale') }}
    </p>
    <p class="text-content-muted text-xs">
      {{ t('app.settings.credentials.mcpAccess.personalHint') }}
    </p>
    <label v-for="scope in groups" :key="scope" class="flex min-w-0 items-start gap-2">
      <Checkbox
        :model-value="selection.includes(scope)"
        @update:model-value="toggle(scope, $event)"
      />
      <span class="min-w-0 break-all">
        {{ scope.split(':')[1] }} ·
        {{ t('app.settings.credentials.mcpAccess.' + scope.split(':')[2]) }}
        <span
          v-if="!['status', 'toggle', 'options', 'configure'].includes(scope.split(':')[2] ?? '')"
          class="text-content-muted block text-xs"
          >{{
            Object.keys(plugins)
              .filter((name) => plugins[name] === scope)
              .join(', ')
          }}</span
        >
      </span>
    </label>
  </fieldset>
</template>
