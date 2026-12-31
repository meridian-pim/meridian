<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { api } from '@/api/client'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'

const kinds = ['projects', 'tags'] as const
type Kind = (typeof kinds)[number]
type Options = Record<Kind, { id: string; name: string }[]>
const props = defineProps<{
  plugin: string
  version: number
  projects: string
  tags: string
  disabled?: boolean
}>()
const emit = defineEmits<{ draft: [kind: Kind, value: string] }>()
const { t } = useI18n()
const search = ref({ projects: '', tags: '' })
const data = ref<Options>()
const failed = ref(false)
const reload = ref(0)
watch(
  () => [props.plugin, props.version, reload.value],
  async (_, __, onCleanup) => {
    const controller = new AbortController()
    onCleanup(() => controller.abort())
    data.value = undefined
    failed.value = false
    if (!props.plugin) return
    try {
      const result = await api.get<Options>(
        '/plugins/' + encodeURIComponent(props.plugin) + '/catalog/options',
        { networkOnly: true, signal: controller.signal },
      )
      if (!controller.signal.aborted) data.value = result
    } catch {
      if (!controller.signal.aborted) failed.value = true
    }
  },
  { immediate: true },
)
const lists = computed(() =>
  kinds.map((kind) => {
    const selected = new Set(props[kind].split(',').filter(Boolean))
    const all = data.value?.[kind] ?? []
    const available = all.filter((o) => selected.has(o.id)).map((o) => o.id)
    const visible = all.filter((o) =>
      o.name.toLowerCase().includes(search.value[kind].trim().toLowerCase()),
    )
    return { kind, selected, visible, available }
  }),
)
function toggle(kind: Kind, selected: Set<string>, id: string) {
  const ids = new Set(selected)
  if (ids.has(id)) ids.delete(id)
  else ids.add(id)
  emit('draft', kind, [...ids].join(','))
}
</script>
<template>
  <section class="min-w-0 space-y-3 rounded-lg border p-3 text-sm">
    <div class="flex items-center justify-between gap-2">
      <strong>{{ t('app.taskBridge.range') }}</strong>
      <Button type="button" size="sm" variant="outline" :disabled="disabled" @click="reload++">{{
        t('app.taskBridge.reload')
      }}</Button>
    </div>
    <p class="text-content-muted text-xs">{{ t('app.taskBridge.scopeHint') }}</p>
    <p v-if="failed" role="alert">{{ t('app.taskBridge.failure') }}</p>
    <p v-else-if="!data">{{ t('common.loading') }}</p>
    <div v-else class="grid gap-4 sm:grid-cols-2">
      <fieldset
        v-for="{ kind, selected, visible, available } in lists"
        :key="kind"
        class="min-w-0 space-y-1"
      >
        <legend class="font-medium">
          {{ t('app.taskBridge.' + kind) }} · {{ selected.size }} / 50
        </legend>
        <Input
          v-model="search[kind]"
          type="search"
          :placeholder="t('app.taskBridge.filter')"
          :aria-label="t('app.taskBridge.filter') + t('app.taskBridge.' + kind)"
        />
        <Button
          v-if="selected.size > available.length"
          variant="outline"
          size="sm"
          type="button"
          :disabled="disabled"
          @click="emit('draft', kind, available.join(','))"
          >{{
            t('app.projectPage.clearMissing', { count: selected.size - available.length })
          }}</Button
        >
        <div class="max-h-44 overflow-y-auto">
          <label
            v-for="item in visible"
            :key="item.id"
            class="flex min-h-10 items-center gap-2 px-1"
          >
            <Checkbox
              :model-value="selected.has(item.id)"
              :disabled="disabled || (selected.size >= 50 && !selected.has(item.id))"
              @update:model-value="toggle(kind, selected, item.id)"
            />
            <span class="[overflow-wrap:anywhere]">{{ item.name }}</span>
          </label>
          <p v-if="!visible.length" class="text-content-muted py-2">
            {{ t('app.taskBridge.noOptions') }}
          </p>
        </div>
      </fieldset>
    </div>
  </section>
</template>
