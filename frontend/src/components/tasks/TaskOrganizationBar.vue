<script setup lang="ts">
import { computed, inject, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQueryClient } from '@tanstack/vue-query'
import { FolderPlus } from '@lucide/vue'
import { ApiError } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import {
  createTaskProject,
  organizeTask,
  type TaskLinkPatch,
  type TaskOccurrenceOut,
} from '@/api/tasks'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { useToast } from '@/composables/useToast'
import { taskOrganizationKey } from './tree'

const props = defineProps<{ projectId?: number; items: TaskOccurrenceOut[] }>()
const emit = defineEmits<{ filter: [id: number | undefined] }>()
const { t } = useI18n()
const { links, projects } = inject(taskOrganizationKey)!
const client = useQueryClient()
const toast = useToast()
const active = ref<TaskOccurrenceOut | null>(null)
const open = ref(false)
const name = ref('')
const project = ref<number | null>(null)
const parent = ref<number | null>(null)
const saving = ref(false)
const original = ref<TaskLinkPatch>({})
const options = ref<TaskOccurrenceOut[]>([])
const candidates = computed(() => {
  const blocked = new Set([Number(active.value?.id)])
  const children = new Map<number, number[]>()
  for (const link of links.value.values()) {
    if (link.parent_id == null) continue
    const list = children.get(link.parent_id) ?? []
    list.push(link.resource_id)
    children.set(link.parent_id, list)
  }
  for (const id of blocked) for (const child of children.get(id) ?? []) blocked.add(child)
  return options.value.filter(
    (item) => typeof item.id === 'number' && !item.is_recurring && !blocked.has(item.id),
  )
})

function edit(item: TaskOccurrenceOut | null) {
  options.value = props.items.filter((candidate) => candidate.resource_revision)
  active.value = item
  name.value = ''
  const link = links.value.get(Number(item?.id))
  project.value = link?.project_id ?? null
  parent.value = link?.parent_id ?? null
  original.value = { project_id: project.value, parent_id: parent.value }
  open.value = true
}
defineExpose({ edit })

async function save() {
  if (saving.value) return
  saving.value = true
  try {
    if (active.value) {
      const changes: TaskLinkPatch = {}
      if (original.value.project_id !== project.value) changes.project_id = project.value
      if (original.value.parent_id !== parent.value) {
        changes.parent_id = parent.value
        changes.parent_revision = options.value.find(
          (item) => item.id === parent.value,
        )?.resource_revision
      }
      if (Object.keys(changes).length && active.value.resource_revision) {
        await organizeTask(Number(active.value.id), {
          ...changes,
          resource_revision: active.value.resource_revision,
        })
      }
    } else {
      await createTaskProject(name.value.trim())
    }
    open.value = false
    toast.success(t(active.value ? 'app.tasks.org.saved' : 'app.tasks.org.created'))
    await client.invalidateQueries({ queryKey: queryKeys.tasks.all })
  } catch (error) {
    toast.error(error instanceof ApiError ? error.message : t('common.error.generic'))
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <div class="flex min-w-0 items-center gap-2">
    <select
      class="bg-background h-8 min-w-0 max-w-52 rounded-md border px-2 text-sm"
      :aria-label="t('app.tasks.org.filter')"
      :value="projectId ?? ''"
      @change="emit('filter', Number(($event.target as HTMLSelectElement).value) || undefined)"
    >
      <option value="">{{ t('app.tasks.org.all') }}</option>
      <option v-if="projectId && !projects.has(projectId)" :value="projectId" disabled>
        {{ t('app.tasks.org.project') }} #{{ projectId }}
      </option>
      <option v-for="[id, label] of projects" :key="id" :value="id">{{ label }}</option>
    </select>
    <Button variant="ghost" size="sm" :disabled="saving" @click="edit(null)">
      <FolderPlus />{{ t('app.tasks.org.new') }}
    </Button>
  </div>
  <Dialog :open="open" @update:open="!saving && (open = $event)">
    <DialogContent @keydown.esc.stop.prevent="!saving && (open = false)">
      <DialogHeader>
        <DialogTitle>{{ t(active ? 'app.tasks.org.edit' : 'app.tasks.org.new') }}</DialogTitle>
        <DialogDescription class="truncate">{{
          active?.summary || t('app.tasks.org.hint')
        }}</DialogDescription>
      </DialogHeader>
      <form class="grid min-w-0 gap-4" @submit.prevent="save">
        <template v-if="active">
          <label class="grid min-w-0 gap-1 text-sm">
            {{ t('app.tasks.org.project') }}
            <select v-model="project" class="bg-background h-9 min-w-0 rounded-md border px-2">
              <option :value="null">{{ t('app.tasks.org.none') }}</option>
              <option v-for="[id, label] of projects" :key="id" :value="id">{{ label }}</option>
            </select>
          </label>
          <label v-if="!active.is_recurring" class="grid min-w-0 gap-1 text-sm">
            {{ t('app.tasks.org.parent') }}
            <select v-model="parent" class="bg-background h-9 min-w-0 rounded-md border px-2">
              <option :value="null">{{ t('app.tasks.org.root') }}</option>
              <option
                v-if="original.parent_id && !candidates.some((c) => c.id === original.parent_id)"
                :value="original.parent_id"
              >
                {{ t('app.tasks.org.outside') }} #{{ original.parent_id }}
              </option>
              <option v-for="item in candidates" :key="item.id" :value="item.id">
                {{ item.summary || t('app.calendar.untitled') }} · #{{ item.id }}
              </option>
            </select>
          </label>
          <p class="text-content-muted text-xs">
            {{ t(active.is_recurring ? 'app.tasks.org.series' : 'app.tasks.org.visible') }}
          </p>
        </template>
        <label v-else class="grid gap-1 text-sm">
          {{ t('app.tasks.org.name') }}
          <Input v-model="name" maxlength="120" required />
        </label>
        <DialogFooter>
          <Button type="button" variant="outline" :disabled="saving" @click="open = false">{{
            t('common.action.cancel')
          }}</Button>
          <Button type="submit" :disabled="saving || (!active && !name.trim())">{{
            t('app.tasks.org.save')
          }}</Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
</template>
