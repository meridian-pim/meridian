<script setup lang="ts">
import { readOnly } from '@/lib/offlineAccess'
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import {
  CalendarDays,
  Flag,
  Folder,
  Tags,
  ChevronDown,
  Bell,
  Repeat,
  Undo2,
  Plus,
} from '@lucide/vue'
import { fetchAddressbooks, fetchCalendars, isReadonlyCollection } from '@/api/collections'
import { queryKeys } from '@/api/queryKeys'
import { fetchTasks } from '@/api/tasks'
import { isApiError } from '@/api/client'
import { snappedCreateTimes } from '@/components/calendar/eventTime'
import ProjectPicker from '@/components/tasks/ProjectPicker.vue'
import { useProjectCatalog } from '@/components/tasks/projectCatalog'
import TagInput from '@/components/form/TagInput.vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { Dialog, DialogContent, DialogTitle, DialogDescription } from '@/components/ui/dialog'
import { useToast } from '@/composables/useToast'
import { todayInZone } from '@/lib/datetime'
import { useAuthStore } from '@/stores/auth'
import { useUiStore } from '@/stores/ui'
import type { QuickContext } from './quickContext'
import { kinds, type Kind, type Fields, parseLine, typeCommand, repeats } from './quickLine'
import { writeQuick, suggestedEnd, type QuickDraft } from './quickWrite'
import QuickLineInput from './QuickLineInput.vue'

const { context } = defineProps<{ context: QuickContext }>()
const { t } = useI18n()
const tr = (key: string) => t('app.quick.' + key)
const ui = useUiStore()
const auth = useAuthStore()
const client = useQueryClient()
const toasts = useToast()
const zone = auth.user?.default_tzid ?? 'UTC'
const today = todayInZone(zone)
const defaults = snappedCreateTimes(today, zone)
const route = useRoute()
const initial: Kind =
  route.name === 'app-calendar'
    ? 'event'
    : route.name === 'app-time'
      ? 'time'
      : route.name === 'app-contacts'
        ? 'contact'
        : 'task'
const chosen = ref<Kind>(initial)
const line = ref('')
const literal = ref(false)
const skipNatural = ref(false)
const command = computed(() => typeCommand(line.value))
const override = ref(false)
// 手动切类后，显式确认才恢复命令控制，避免编辑正文时旧命令重新生效。
const kind = computed(() =>
  literal.value || override.value ? chosen.value : (command.value ?? chosen.value),
)
const schedule = computed(() => kind.value === 'event' || kind.value === 'task')
const catalog = useProjectCatalog()
const list = computed(() => catalog.query.data.value?.projects ?? [])
const input = ref<InstanceType<typeof QuickLineInput>>()
const busy = ref(false)
const error = ref('')
const help = ref(false)
const search = ref('')
const confirmClose = ref(false)
const more = ref(false)
const section = ref('')
const acceptedTags = reactive<Record<Kind, string[]>>({
  task: [],
  event: [],
  time: [],
  contact: [],
})
type Manual = Partial<QuickDraft> & { removedTags?: string[] }
const manual = reactive<Record<Kind, Manual>>({ task: {}, event: {}, time: {}, contact: {} })
const edits = computed(() => manual[kind.value])
const parsed = computed(() =>
  parseLine(line.value, kind.value, today, list.value, skipNatural.value),
)
const calendars = useQuery({
  queryKey: queryKeys.collections.calendar,
  queryFn: ({ signal }) => fetchCalendars(signal),
})
const books = useQuery({
  queryKey: queryKeys.collections.addressbook,
  queryFn: ({ signal }) => fetchAddressbooks(signal),
  enabled: computed(() => kind.value === 'contact'),
})
const destinations = computed(() => {
  const contact = kind.value === 'contact'
  const component = kind.value === 'event' ? 'VEVENT' : 'VTODO'
  return ((contact ? books : calendars).data.value?.items ?? []).filter(
    (c) =>
      !isReadonlyCollection(c) &&
      (contact || !c.supported_components.length || c.supported_components.includes(component)),
  )
})
const target = computed(() => {
  const id = edits.value.target ?? (kind.value === 'contact' ? context.book : context.calendar)
  return (
    destinations.value.find((c) => c.id === id) ??
    (edits.value.target ? undefined : destinations.value[0])
  )
})
const draft = computed<QuickDraft>(() => {
  const a: Partial<Fields> = literal.value ? {} : parsed.value.fields
  const m = edits.value
  const event = kind.value === 'event'
  const start = m.start ?? a.start ?? (event ? (context.start ?? defaults.start) : '')
  const due = m.due ?? a.due ?? ''
  const end =
    m.end ??
    a.end ??
    (event
      ? m.start !== undefined || a.start
        ? suggestedEnd(start)
        : (context.end ?? defaults.end)
      : '')
  const mixed = kind.value === 'task' && start && due && start.includes('T') !== due.includes('T')
  return {
    kind: kind.value,
    title: literal.value ? line.value : parsed.value.title,
    target: target.value?.id ?? 0,
    project: m.project !== undefined ? m.project : (a.project ?? context.project ?? null),
    start: mixed && !start.includes('T') ? start + 'T00:00' : start,
    end,
    due: mixed && !due.includes('T') ? due + 'T23:59' : due,
    priority: m.priority ?? a.priority ?? 0,
    reminder: m.reminder ?? a.reminder ?? '',
    repeat: m.repeat ?? a.repeat ?? '',
    tags: [
      ...new Set([
        ...(m.tags ?? acceptedTags[kind.value]),
        ...(a.tags ?? []).filter((tag) => !m.removedTags?.includes(tag)),
      ]),
    ],
    location: m.location ?? '',
    description: m.description ?? '',
    phone: m.phone ?? '',
    email: m.email ?? '',
    parent: m.parent,
  }
})
const projectName = computed(() => list.value.find((p) => p.id === draft.value.project)?.name)
const dirty = computed(
  () => !!line.value || kinds.some((k) => Object.keys(manual[k]).length || acceptedTags[k].length),
)
const parentSearch = ref('')
const parents = useQuery({
  queryKey: computed(() => ['tasks', 'quick-parent', parentSearch.value] as const),
  queryFn: ({ signal, queryKey }) =>
    fetchTasks({ view: 'all', q: queryKey[2] || undefined, limit: 60 }, signal, true),
  enabled: computed(() => kind.value === 'task' && section.value === 'parent'),
})
const candidates = computed(() => [
  ...new Map(
    parents.data.value?.items
      .filter((p) => p.resource_revision && typeof p.id === 'number')
      .map((p) => [p.id, p]),
  ).values(),
])
// 手动添加、移除只记录差量。禁用命令后不能把同一行自动标签带进手填值。
function setTags(next: string[]) {
  const automatic = literal.value ? [] : (parsed.value.fields.tags ?? [])
  const old = edits.value.tags ?? acceptedTags[kind.value]
  edits.value.tags = next.filter((tag) => old.includes(tag) || !automatic.includes(tag))
  if (!literal.value) edits.value.removedTags = automatic.filter((tag) => !next.includes(tag))
}
function selectParent(e: Event) {
  const id = Number((e.target as HTMLSelectElement).value)
  const p = candidates.value.find((row) => row.id === id)
  edits.value.parent = p?.resource_revision ? { id, revision: p.resource_revision } : undefined
}
function focus() {
  void nextTick(() => input.value?.focus())
}
function choose(k: Kind) {
  chosen.value = k
  override.value = true
  focus()
}
function toggle(which: string) {
  if (which === 'more') {
    more.value = !more.value
    section.value = ''
  } else section.value = section.value === which ? '' : which
}
watch(kind, () => {
  section.value = ''
  error.value = ''
})
function reset() {
  chosen.value = kind.value
  line.value = ''
  override.value = false
  literal.value = false
  skipNatural.value = false
  for (const k of kinds) {
    manual[k] = {}
    acceptedTags[k] = []
  }
  help.value = false
  search.value = ''
  parentSearch.value = ''
  more.value = false
  section.value = ''
  confirmClose.value = false
  focus()
}
function resume() {
  confirmClose.value = false
  focus()
}
function close() {
  if (busy.value) return
  if (dirty.value) confirmClose.value = true
  else ui.quickOpen = false
}
async function submit(again = false) {
  if (readOnly.value) return
  if (busy.value || confirmClose.value) return
  if (
    !literal.value &&
    kind.value !== 'contact' &&
    /(?:^|\s)[+＋][^\d\s]/.test(line.value) &&
    !catalog.query.data.value
  ) {
    error.value = t('app.tasks.org.unavailable')
    return
  }
  const d = draft.value
  if (d.reminder && !/^\d{1,6}$/.test(d.reminder)) {
    error.value = tr('invalid')
    return
  }
  busy.value = true
  error.value = ''
  try {
    await writeQuick(d, zone, tr('invalid'))
    const key = { task: 'tasks', contact: 'contacts', time: 'time', event: 'events' } as const
    for (const group of [key[d.kind], 'search', 'tags', 'collections'])
      void client.invalidateQueries({ queryKey: [group] })
    toasts.success(t('app.quick.saved', { kind: tr(d.kind) }))
    if (again) reset()
    else ui.quickOpen = false
  } catch (e) {
    error.value = isApiError(e)
      ? e.message
      : e instanceof Error && e.message === tr('invalid')
        ? e.message
        : t('common.error.generic')
  } finally {
    busy.value = false
  }
}
function keyboard(e: KeyboardEvent) {
  if (e.isComposing || e.keyCode === 229 || busy.value) return
  if (e.altKey && !e.ctrlKey && !e.metaKey) {
    const k = kinds[Number(e.key) - 1]
    if (k) {
      e.preventDefault()
      choose(k)
    }
  }
}
const rows = computed(() => {
  const entries = [
    ...(kind.value !== 'contact'
      ? [['date', '; ；', kind.value === 'time' ? '；昨天14：00-16：00' : '；明天14：00-16：00']]
      : []),
    ...(kind.value === 'task' ? [['due', '! ！', '！周五18。30']] : []),
    ...(schedule.value
      ? [
          ['reminder', '/提醒 /a', '/a 15m'],
          ['repeat', '/重复 /r', '/r 每周一'],
          ['priority', 'p1–p3', 'p1 ' + tr('high')],
        ]
      : []),
    ...(kind.value !== 'contact' ? [['project', '+ ＋', '+物理']] : []),
    ...(kind.value !== 'time' ? [['tags', '# ＃', '#学习']] : []),
    ['mention', '@ ＠', '@名称'],
    ['switch', '/ ／', tr('switchExamples')],
    ['again', 'Ctrl / ⌘', 'Enter'],
  ]
  return entries
    .map(([id, code, example]) => ({ name: tr(id!), code, example }))
    .filter((row) =>
      Object.values(row).join(' ').toLowerCase().includes(search.value.trim().toLowerCase()),
    )
})
const dates = computed<('start' | 'due' | 'end')[]>(() =>
  kind.value === 'task' ? ['start', 'due'] : ['start', 'end'],
)
function setDate(key: 'start' | 'due' | 'end', raw: string) {
  edits.value[key] = raw
}
const selectStyle = 'h-9 w-full min-w-0 truncate rounded-md border bg-background px-2 text-sm'
</script>
<template>
  <Dialog
    :open="true"
    @update:open="
      (v) => {
        if (!v) close()
      }
    "
  >
    <DialogContent
      class="gap-3 p-4 sm:max-w-xl"
      @open-auto-focus.prevent="focus"
      @keydown="keyboard"
      @escape-key-down="
        (e) => {
          if (e.isComposing || e.keyCode === 229) e.preventDefault()
        }
      "
    >
      <DialogTitle class="sr-only">{{ tr('title') }}</DialogTitle>
      <DialogDescription class="sr-only">{{ tr('again') }} Ctrl Enter</DialogDescription>
      <fieldset :disabled="busy || readOnly" class="grid min-w-0 gap-3">
        <div class="flex min-w-0 gap-1 pr-7">
          <Button
            v-for="(k, i) in kinds"
            :key="k"
            size="sm"
            :variant="k === kind ? 'secondary' : 'ghost'"
            :aria-pressed="kind === k"
            class="shrink px-2"
            :title="tr(k) + ' Alt+' + (i + 1)"
            :aria-keyshortcuts="'Alt+' + (i + 1)"
            @click="choose(k)"
            >{{ tr(k) }}</Button
          >
        </div>
        <QuickLineInput
          ref="input"
          v-model="line"
          :kind="kind"
          :literal="literal"
          :busy="busy"
          @submit="submit"
          @project="edits.project = $event"
          @tag="(edits.tags ?? acceptedTags[kind]).push($event)"
        />
        <div class="flex min-w-0 flex-wrap gap-1 empty:hidden">
          <Button
            v-if="!literal && override && command && command !== kind"
            size="sm"
            variant="outline"
            @click="override = false"
            >{{ tr('useCommand') }} <span>{{ tr(command) }}</span></Button
          >
          <template v-if="kind !== 'contact'">
            <template v-for="key in dates" :key="key">
              <Button
                v-if="draft[key]"
                size="sm"
                variant="secondary"
                class="max-w-full text-xs"
                @click="toggle('date')"
                ><Flag v-if="key === 'due'" /><CalendarDays v-else />{{ tr(key) }}
                {{ draft[key].replace('T', ' ') }}</Button
              >
            </template>
            <Button
              v-if="!literal && parsed.natural"
              variant="ghost"
              size="sm"
              @click="skipNatural = true"
              ><Undo2 />{{ tr('undo') }}</Button
            >
            <Button
              v-if="schedule && draft.priority"
              size="sm"
              variant="secondary"
              @click="toggle('priority')"
              ><span
                :class="draft.priority === 1 ? 'bg-destructive' : 'bg-primary'"
                class="size-2 rounded-full"
              />{{
                tr(draft.priority === 1 ? 'high' : draft.priority === 5 ? 'medium' : 'low')
              }}</Button
            >
            <Button
              v-if="draft.project"
              variant="secondary"
              size="sm"
              class="max-w-full"
              @click="toggle('project')"
              ><Folder /><span class="truncate">{{
                projectName ?? '#' + draft.project
              }}</span></Button
            >
            <Button
              v-if="schedule && draft.reminder"
              size="sm"
              variant="secondary"
              @click="toggle('reminder')"
              ><Bell />{{ draft.reminder }} {{ tr('minutes') }}</Button
            >
            <Button
              v-if="schedule && draft.repeat"
              size="sm"
              variant="secondary"
              @click="toggle('repeat')"
              ><Repeat />{{ draft.repeat }}</Button
            >
          </template>
          <Button
            v-if="kind !== 'time' && draft.tags.length"
            size="sm"
            variant="secondary"
            class="max-w-full"
            @click="toggle('tags')"
            ><Tags /><span class="truncate">{{ draft.tags.join('  ') }}</span></Button
          >
        </div>
        <div class="flex flex-wrap gap-1">
          <Button
            v-for="s in schedule
              ? ['reminder', 'repeat', 'description', ...(kind === 'task' ? ['parent'] : [])]
              : kind === 'contact'
                ? ['phone', 'email', 'description']
                : ['date']"
            :key="s"
            size="sm"
            :variant="section === s ? 'secondary' : 'ghost'"
            class="gap-0.5 px-1.5 text-xs"
            @click="toggle(s)"
            ><Plus />{{ tr(s) }}</Button
          >
          <Button
            size="sm"
            variant="ghost"
            class="ml-auto px-2"
            :aria-expanded="more"
            @click="toggle('more')"
            >{{ tr('more') }}<ChevronDown :class="{ 'rotate-180': more }"
          /></Button>
        </div>
        <div v-if="more || section || kind === 'time'" class="grid min-w-0 gap-2 text-sm">
          <div
            v-if="kind === 'time' || (schedule && (more || section === 'date'))"
            class="grid min-w-0 gap-2 sm:grid-cols-2"
          >
            <label v-for="key in dates" :key="key" class="grid min-w-0 gap-1">
              <span class="flex flex-wrap gap-2"
                >{{ tr(key) }} <span class="text-content-muted">{{ zone }}</span></span
              >
              <input
                :type="draft[key] && !draft[key].includes('T') ? 'date' : 'datetime-local'"
                :value="draft[key]"
                :class="selectStyle"
                :aria-label="tr(key)"
                @change="setDate(key, ($event.target as HTMLInputElement).value)"
              />
            </label>
          </div>
          <span v-if="kind === 'time'" class="text-muted-foreground">{{ tr('closedOnly') }}</span>
          <label
            v-if="kind !== 'contact' && (more || section === 'project')"
            class="grid min-w-0 gap-1"
            >{{ tr('project')
            }}<ProjectPicker
              :model-value="draft.project"
              @update:model-value="edits.project = $event ?? null"
          /></label>
          <div v-if="schedule" class="grid min-w-0 grid-cols-2 gap-2 empty:hidden">
            <label v-if="more || section === 'priority'" class="grid gap-1"
              >{{ tr('priority')
              }}<select
                :class="selectStyle"
                :value="draft.priority"
                @change="edits.priority = Number(($event.target as HTMLSelectElement).value)"
              >
                <option
                  v-for="(name, n) in { 0: 'none', 1: 'high', 5: 'medium', 9: 'low' }"
                  :key="n"
                  :value="n"
                >
                  {{ tr(name) }}
                </option>
              </select></label
            >
            <label v-if="more || section === 'reminder'" class="grid gap-1"
              >{{ tr('reminder') }} ({{ tr('minutes') }})<Input
                type="number"
                min="0"
                :model-value="draft.reminder"
                @update:model-value="edits.reminder = String($event)"
            /></label>
            <label v-if="more || section === 'repeat'" class="grid gap-1"
              >{{ tr('repeat')
              }}<select
                :class="selectStyle"
                :value="draft.repeat"
                @change="edits.repeat = ($event.target as HTMLSelectElement).value"
              >
                <option value="">{{ tr('none') }}</option>
                <option v-for="(_, r) in repeats" :key="r" :value="r">{{ r }}</option>
              </select></label
            >
            <label v-if="more" class="grid gap-1"
              >{{ tr('location') }}<Input v-model="edits.location"
            /></label>
          </div>
          <template v-if="kind === 'task' && section === 'parent'">
            <Input v-model="parentSearch" :placeholder="tr('findParent')" />
            <select
              :class="selectStyle"
              :aria-label="tr('parent')"
              :value="draft.parent?.id ?? 0"
              @change="selectParent"
            >
              <option :value="0">{{ tr('noParent') }}</option>
              <option
                v-if="draft.parent && !candidates.some((p) => p.id === draft.parent?.id)"
                :value="draft.parent.id"
                disabled
              >
                #{{ draft.parent.id }}
              </option>
              <option v-for="p in candidates" :key="p.id" :value="p.id">
                {{ p.summary }} #{{ p.id }}
              </option>
            </select>
          </template>
          <template v-if="kind === 'contact'">
            <label v-if="more || section === 'phone'"
              >{{ tr('phone') }}<Input v-model="edits.phone" type="tel"
            /></label>
            <label v-if="more || section === 'email'"
              >{{ tr('email') }}<Input v-model="edits.email" type="email"
            /></label>
          </template>
          <TagInput
            v-if="kind !== 'time' && (more || section === 'tags')"
            :model-value="draft.tags"
            @update:model-value="setTags($event)"
          />
          <label v-if="kind !== 'time' && (more || section === 'description')"
            >{{ tr('description') }}<Textarea v-model="edits.description" rows="2" class="min-h-14"
          /></label>
          <Button
            v-if="Object.keys(edits).length"
            size="sm"
            variant="ghost"
            @click="manual[kind] = {}"
            ><Undo2 />{{ tr('resetManual') }}</Button
          >
        </div>
        <p v-if="draft.parent" class="text-sm">{{ tr('parent') }} #{{ draft.parent.id }}</p>
        <p v-if="error" role="alert" class="text-destructive text-sm">{{ error }}</p>
        <div class="flex min-w-0 items-center justify-between gap-2">
          <div v-if="kind !== 'time'" class="flex min-w-0 items-center gap-1.5">
            <span
              class="size-2.5 shrink-0 rounded-full bg-primary"
              :style="{ backgroundColor: target?.color || undefined }"
            />
            <select
              :class="selectStyle"
              :aria-label="tr(kind === 'contact' ? 'book' : 'calendar')"
              :value="draft.target"
              @change="edits.target = Number(($event.target as HTMLSelectElement).value)"
            >
              <option v-if="!target" :value="0">{{ tr('noTarget') }}</option>
              <option v-for="c in destinations" :key="c.id" :value="c.id">{{ c.name }}</option>
            </select>
          </div>
          <span v-else />
          <Button
            :disabled="!draft.title.trim() || (!target && kind !== 'time')"
            :title="tr('again') + ' Ctrl+Enter'"
            @click="submit(false)"
            >{{ tr('create') }}<kbd class="hidden text-sm opacity-80 sm:inline">Enter</kbd></Button
          >
        </div>
        <div class="flex items-center justify-between border-t pt-2 text-sm">
          <label class="flex min-h-8 items-center gap-2"
            ><input v-model="literal" type="checkbox" class="size-4 accent-primary" />{{
              tr('literal')
            }}</label
          >
          <Button variant="ghost" size="sm" class="px-1" :aria-expanded="help" @click="help = !help"
            >{{ tr('help') }}<ChevronDown :class="{ 'rotate-180': help }"
          /></Button>
        </div>
        <div v-if="help" class="grid min-w-0 gap-2">
          <Input v-model="search" type="search" :placeholder="tr('find')" />
          <div class="max-h-48 overflow-auto">
            <div
              v-for="r in rows"
              :key="r.name"
              class="grid grid-cols-[1fr_1fr_2fr] gap-1 border-b py-1.5 text-xs"
            >
              <span>{{ r.name }}</span
              ><code>{{ r.code }}</code
              ><span class="break-words text-muted-foreground">{{ r.example }}</span>
            </div>
          </div>
        </div>
        <div v-if="confirmClose" role="alert" class="flex items-center justify-end gap-1 text-sm">
          {{ tr('discard')
          }}<Button variant="ghost" size="sm" @click="resume">{{ tr('back') }}</Button
          ><Button variant="destructive" size="sm" @click="ui.quickOpen = false">{{
            tr('drop')
          }}</Button>
        </div>
      </fieldset>
    </DialogContent>
  </Dialog>
</template>
