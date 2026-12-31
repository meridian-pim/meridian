<script setup lang="ts">
import { computed, ref, nextTick } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQueryClient } from '@tanstack/vue-query'
import {
  ChevronRight,
  Folder,
  FolderTree,
  Pencil,
  Trash2,
  FolderPlus,
  Plus,
  Target,
} from '@lucide/vue'
import { api, isApiError } from '@/api/client'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTrigger,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from '@/components/ui/dialog'
import { useProjectCatalog, catalogKey, type Entry } from './projectCatalog'
const { t } = useI18n()
const tr = (k: string) => t('app.tasks.org.' + k)
const { query, path, label } = useProjectCatalog()
const data = query.data
const client = useQueryClient()
const emit = defineEmits<{ filter: [id: number] }>()
const open = ref(false)
const busy = ref(false)
const error = ref('')
const search = ref('')
const folded = ref(new Set<number>())
const parent = ref<number | null>(null)
const name = ref('')
const form = ref<{ folder: boolean; id?: number; revision: string; remove: boolean } | null>(null)
const panel = ref<HTMLElement>()
type Row = Entry & { folder: boolean; depth: number }
const rows = computed(() => {
  const children = new Map<number | null, Row[]>()
  function add(item: Entry, folder: boolean) {
    const group = children.get(item.parent_id) ?? []
    group.push({ ...item, folder, depth: 0 })
    children.set(item.parent_id, group)
  }
  for (const item of data.value?.folders ?? []) add(item, true)
  for (const item of data.value?.projects ?? []) add(item, false)
  const result: Row[] = []
  const stack = [...(children.get(null) ?? [])].reverse()
  const q = search.value.trim().toLowerCase()
  while (stack.length) {
    const row = stack.pop()!
    if (!q || row.name.toLowerCase().includes(q)) result.push(row)
    if (row.folder && (q || !folded.value.has(row.id))) {
      for (const child of [...(children.get(row.id) ?? [])].reverse())
        stack.push({ ...child, depth: row.depth + 1 })
    }
  }
  return result
})
const choices = computed(
  () =>
    data.value?.folders.filter(
      (f) =>
        !form.value?.folder || !form.value.id || !path(f.id).some((a) => a.id === form.value?.id),
    ) ?? [],
)
function edit(folder: boolean, row?: Row, remove = false, at: number | null = null) {
  if (!data.value) return
  form.value = { folder, id: row?.id, revision: data.value.revision, remove }
  name.value = row?.name ?? ''
  parent.value = row?.parent_id ?? at
  error.value = ''
  void nextTick(() => panel.value?.querySelector('input')?.focus())
}
function back() {
  form.value = null
  error.value = ''
}
function toggle(id: number) {
  if (folded.value.has(id)) folded.value.delete(id)
  else folded.value.add(id)
}
async function locate(id: number) {
  for (const f of path(id)) folded.value.delete(f.id)
  search.value = ''
  await nextTick()
  const target = panel.value?.querySelector<HTMLButtonElement>('[data-folder="' + id + '"]')
  target?.focus()
  target?.scrollIntoView({ block: 'nearest' })
}
async function save() {
  const action = form.value
  if (!action || busy.value) return
  busy.value = true
  const url = action.folder ? '/tasks/folders' : '/tasks/projects'
  const body = { name: name.value.trim(), revision: action.revision, parent_id: parent.value }
  try {
    if (action.remove)
      await api.delete(url + '/' + action.id, { query: { revision: action.revision } })
    else if (action.id) await api.patch(url + '/' + action.id, body)
    else if (action.folder) await api.post(url, body)
    else
      await api.post(url, { name: body.name, folder_id: parent.value, revision: action.revision })
    back()
    search.value = ''
    await Promise.all([
      client.invalidateQueries({ queryKey: catalogKey }),
      client.invalidateQueries({ queryKey: ['tasks', 'organization'] }),
    ])
    if (parent.value) await locate(parent.value)
  } catch (e) {
    if (isApiError(e) && e.status === 412) {
      await query.refetch()
      back()
      error.value = tr('catalogChanged')
    } else error.value = isApiError(e) ? e.message : t('common.error.generic')
  } finally {
    busy.value = false
  }
}
function escape(e: KeyboardEvent) {
  if (form.value) {
    e.preventDefault()
    if (!busy.value) back()
  }
}
</script>
<template>
  <Dialog
    :open="open"
    @update:open="
      (v) => {
        if (!busy) {
          open = v
          back()
          search = ''
          if (v) void query.refetch()
        }
      }
    "
  >
    <DialogTrigger as-child
      ><Button variant="outline" size="icon-sm" :aria-label="tr('manage')" :title="tr('manage')"
        ><FolderTree /></Button
    ></DialogTrigger>
    <DialogContent class="gap-3 p-4 sm:max-w-xl" @escape-key-down="escape">
      <DialogHeader class="min-w-0 pr-6">
        <DialogTitle>{{
          form
            ? form.remove
              ? tr('remove')
              : form.id
                ? tr('move')
                : tr(form.folder ? 'folderNew' : 'new')
            : tr('manage')
        }}</DialogTitle>
        <DialogDescription class="break-words">{{
          tr(form?.remove ? 'emptyOnly' : 'treeHint')
        }}</DialogDescription>
      </DialogHeader>
      <div ref="panel" class="min-w-0 text-sm">
        <p v-if="error" role="alert" class="text-danger mb-2">{{ error }}</p>
        <form v-if="form" class="grid min-w-0 gap-3" @submit.prevent="save">
          <p v-if="form.remove" class="break-all">{{ name }}</p>
          <template v-else>
            <label class="grid min-w-0 gap-1"
              >{{ tr(form.folder ? 'folderName' : 'name')
              }}<Input v-model="name" required maxlength="120"
            /></label>
            <label class="grid min-w-0 gap-1"
              >{{ tr('destination')
              }}<select
                v-model="parent"
                class="bg-background h-9 min-w-0 truncate rounded-md border px-2"
              >
                <option :value="null">{{ tr('top') }}</option>
                <option v-for="f in choices" :key="f.id" :value="f.id">{{ label(f) }}</option>
              </select></label
            >
            <p v-if="parent" class="text-muted-foreground max-h-24 overflow-auto break-all text-xs">
              {{
                path(parent)
                  .map((x) => x.name)
                  .join(' / ')
              }}
            </p>
          </template>
          <DialogFooter>
            <Button type="button" variant="outline" :disabled="busy" @click="back">{{
              t('common.action.cancel')
            }}</Button>
            <Button
              type="submit"
              :disabled="busy || !name.trim()"
              :variant="form.remove ? 'destructive' : 'default'"
              >{{ tr(form.remove ? 'remove' : 'save') }}</Button
            >
          </DialogFooter>
        </form>
        <template v-else>
          <div class="flex flex-wrap gap-2">
            <Button size="sm" variant="outline" :disabled="!data" @click="edit(true)"
              ><FolderPlus />{{ tr('folderNew') }}</Button
            >
            <Button size="sm" variant="outline" :disabled="!data" @click="edit(false)"
              ><Plus />{{ tr('new') }}</Button
            >
          </div>
          <Input
            v-model="search"
            type="search"
            class="my-2"
            :placeholder="tr('search')"
            :aria-label="tr('search')"
          />
          <Button v-if="query.isError.value" variant="outline" @click="query.refetch()">{{
            t('common.action.retry')
          }}</Button>
          <p v-else-if="!data">{{ t('common.loading') }}</p>
          <p v-else-if="!rows.length" class="text-muted-foreground py-3">{{ tr('empty') }}</p>
          <ul class="max-h-[52dvh] overflow-y-auto">
            <li
              v-for="row in rows"
              :key="String(row.folder) + row.id"
              class="border-b py-1"
              :style="{ paddingInlineStart: Math.min(row.depth, 4) * 10 + 'px' }"
            >
              <div class="flex items-center gap-1">
                <button
                  type="button"
                  class="hover:bg-muted flex h-9 min-w-0 flex-1 items-center gap-1 rounded px-1 text-left"
                  :data-folder="row.folder ? row.id : undefined"
                  :aria-expanded="row.folder ? !folded.has(row.id) : undefined"
                  :title="label(row)"
                  @click="
                    row.folder
                      ? search
                        ? locate(row.id)
                        : toggle(row.id)
                      : (emit('filter', row.id), (open = false))
                  "
                >
                  <ChevronRight
                    v-if="row.folder"
                    class="size-4 shrink-0"
                    :class="!folded.has(row.id) && 'rotate-90'"
                  />
                  <component
                    :is="row.folder ? Folder : Target"
                    class="text-muted-foreground size-4 shrink-0"
                  />
                  <span class="truncate">{{ row.name }}</span>
                </button>
                <Button
                  v-if="row.folder"
                  size="icon-sm"
                  variant="ghost"
                  :aria-label="tr('sub') + ' ' + row.name"
                  :title="tr('sub')"
                  @click="edit(true, undefined, false, row.id)"
                  ><FolderPlus
                /></Button>
                <Button
                  size="icon-sm"
                  variant="ghost"
                  :aria-label="tr('move') + ' ' + row.name"
                  :title="tr('move')"
                  @click="edit(row.folder, row)"
                  ><Pencil
                /></Button>
                <Button
                  v-if="row.folder"
                  size="icon-sm"
                  variant="ghost"
                  :aria-label="tr('remove') + ' ' + row.name"
                  :title="tr('remove')"
                  @click="edit(true, row, true)"
                  ><Trash2
                /></Button>
              </div>
              <button
                v-if="row.parent_id && (search || row.depth > 4)"
                class="text-muted-foreground block w-full truncate text-left text-xs hover:underline"
                :title="label(row)"
                @click="locate(row.parent_id)"
              >
                {{
                  path(row.parent_id)
                    .map((f) => f.name)
                    .join(' / ')
                }}
              </button>
            </li>
          </ul>
        </template>
      </div>
    </DialogContent>
  </Dialog>
</template>
