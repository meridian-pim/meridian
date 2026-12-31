<script setup lang="ts">
import { readOnly } from '@/lib/offlineAccess'
import { computed, inject, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { Bell, ChevronRight, FolderInput, Lock, LockOpen, Plus, X } from '@lucide/vue'

import type { TaskOccurrenceOut } from '@/api/tasks'
import ItemContextMenu from '@/components/common/ItemContextMenu.vue'
import FollowCursorInfo from '@/components/common/FollowCursorInfo.vue'
import { taskOrganizationKey, type TreeRow } from './tree'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Badge } from '@/components/ui/badge'
import { Checkbox } from '@/components/ui/checkbox'
import { isTaskCompleted, occurrenceDueIso, occurrenceDueKey } from '@/components/tasks/grouping'
import { overdueMs, useOverdueLabel, useTaskClock } from './deadline'
import { priorityBand } from '@/components/tasks/priority'
import { occurrenceRowKey } from '@/components/tasks/complete'
import { useTagColors } from '@/composables/useTagColors'
import { formatCivilDateLabel, formatDateTimeLabel } from '@/lib/datetime'
import { tagBadgeStyle } from '@/lib/tags'
import { useAuthStore } from '@/stores/auth'

const STATUS_I18N = {
  'NEEDS-ACTION': 'needsAction',
  'IN-PROCESS': 'inProcess',
  COMPLETED: 'completed',
  CANCELLED: 'cancelled',
} as const

const props = withDefaults(
  defineProps<{
    branch?: TreeRow
    item: TaskOccurrenceOut
    sourceReadonly: boolean
    canOverlayEdit: boolean
    now?: Date
    selected?: boolean
    tagLimit?: number | null
  }>(),
  { tagLimit: 2 },
)

const emit = defineEmits<{
  branch: []
  toggle: [completed: boolean]
  open: []
  edit: []
  delete: []
  history: []
}>()

const { t, locale } = useI18n()
const org = inject(taskOrganizationKey, null)
const canOrganize = computed(
  () =>
    org?.ready.value &&
    !props.sourceReadonly &&
    typeof props.item.id === 'number' &&
    !!props.item.resource_revision,
)
const project = computed(() =>
  org?.projects.value.get(org.links.value.get(Number(props.item.id))?.project_id ?? 0),
)
// 行会随折叠和分页卸载，草稿及开始编辑时的父项版本随当前页面保留。
const draft = computed(() => org?.drafts.get(Number(props.item.id)))
const input = ref<InstanceType<typeof Input> | null>(null)
async function startChild() {
  if (!draft.value)
    org?.drafts.set(Number(props.item.id), { parent: props.item, summary: '', busy: false })
  await nextTick()
  input.value?.$el.focus()
}
function cancelChild() {
  if (!draft.value?.busy) org?.drafts.delete(Number(props.item.id))
}
async function submit() {
  const current = draft.value
  if (!current?.summary.trim() || current.busy || !org) return
  current.busy = true
  try {
    if (await org.add(current.parent, current.summary.trim()))
      org.drafts.delete(Number(current.parent.id))
  } finally {
    current.busy = false
  }
}
const { colorFor } = useTagColors()
const auth = useAuthStore()
const timeZone = computed(() => auth.user?.default_tzid ?? 'UTC')

const completed = computed(() => isTaskCompleted(props.item))
const clock = useTaskClock()
const formatLate = useOverdueLabel()
const overdue = computed(() =>
  formatLate(overdueMs(props.item, props.now ?? clock.value, timeZone.value)),
)
const overlayHasCoverage = computed(
  () => props.item.overlay !== 'none' || props.item.overlay_hidden,
)
const dueLabel = computed(() => {
  if (props.item.undated) return ''
  const iso = occurrenceDueIso(props.item)
  if (!iso) return ''
  if (!props.item.is_all_day) {
    return formatDateTimeLabel(iso, locale.value, timeZone.value)
  }
  const key = occurrenceDueKey(props.item, timeZone.value)
  if (!key) return ''
  return formatCivilDateLabel(key, locale.value, timeZone.value)
})
const priorityLabel = computed(() => {
  const band = priorityBand(props.item.priority)
  if (band === 'none') return ''
  return t(`app.tasks.priority.${band}`)
})
const priorityClass = computed(() => {
  const band = priorityBand(props.item.priority)
  if (band === 'high') return 'text-danger'
  if (band === 'medium') return 'text-warning'
  return 'text-content-muted'
})
const rowTags = computed(() =>
  (props.tagLimit === null ? props.item.tags : props.item.tags.slice(0, props.tagLimit)).map(
    (name) => ({ name, color: colorFor(name) }),
  ),
)
const titleText = computed(() => props.item.summary || t('app.calendar.untitled'))
const statusLabel = computed(() => {
  const raw = props.item.status
  if (!raw) return ''
  const key = STATUS_I18N[raw.toUpperCase() as keyof typeof STATUS_I18N]
  return key ? t(`app.tasks.status.${key}`) : raw
})
const tooltipTagsLine = computed(() =>
  props.item.tags.length ? props.item.tags.map((name) => `#${name}`).join(' ') : '',
)

const contextMenuOpen = ref(false)

function onContextMenu(): void {
  contextMenuOpen.value = true
}

function onPointerDown(event: PointerEvent): void {
  if (event.button !== 2) contextMenuOpen.value = false
}

function onKeyDown(event: KeyboardEvent): void {
  if (event.key === 'Escape') contextMenuOpen.value = false
}

onMounted(() => {
  document.addEventListener('pointerdown', onPointerDown)
  document.addEventListener('keydown', onKeyDown)
})

onUnmounted(() => {
  document.removeEventListener('pointerdown', onPointerDown)
  document.removeEventListener('keydown', onKeyDown)
})

function onChecked(value: boolean | 'indeterminate'): void {
  if (!props.canOverlayEdit) return
  if (value === 'indeterminate') return
  emit('toggle', value)
}
</script>

<template>
  <li
    :data-task-key="occurrenceRowKey(item)"
    :data-completed="completed ? 'true' : 'false'"
    :data-overdue="overdue ? 'true' : 'false'"
    class="border-border-subtle border-b"
    :class="[
      item.overlay_hidden ? 'opacity-30' : completed && 'opacity-50',
      selected && 'bg-surface-sunken ring-2 ring-inset ring-brand',
      overdue && !completed && 'border-l-warning bg-warning/15 border-l-2',
    ]"
    :aria-current="selected ? 'true' : undefined"
  >
    <ItemContextMenu
      :can-edit="canOverlayEdit"
      :can-delete="canOverlayEdit"
      has-history
      @details="emit('open')"
      @edit="emit('edit')"
      @delete="emit('delete')"
      @history="emit('history')"
    >
      <FollowCursorInfo :disabled="contextMenuOpen">
        <div
          class="flex min-h-10 items-center gap-1.5 px-2 transition-opacity duration-fast sm:gap-2 sm:px-4"
          :style="
            branch?.depth ? { marginInlineStart: `min(${branch.depth * 16}px, 15%)` } : undefined
          "
          @contextmenu="onContextMenu"
        >
          <Button
            v-if="branch?.count"
            size="icon-sm"
            variant="ghost"
            :aria-label="
              t(branch.collapsed ? 'app.tasks.org.expand' : 'app.tasks.org.collapse', {
                count: branch.count,
              })
            "
            :aria-expanded="!branch.collapsed"
            @click="emit('branch')"
          >
            <ChevronRight :class="!branch.collapsed && 'rotate-90'" />
          </Button>
          <span
            v-else-if="branch?.depth"
            class="text-content-muted w-8 shrink-0 text-center text-xs"
            aria-hidden="true"
            >↳</span
          >
          <span
            class="size-2 shrink-0 rounded-full"
            :class="sourceReadonly && 'readonly-stripe'"
            :style="item.collection_color ? { backgroundColor: item.collection_color } : undefined"
          />
          <LockOpen
            v-if="sourceReadonly && overlayHasCoverage"
            class="text-readonly size-4 shrink-0"
            data-testid="task-readonly-lock"
            :aria-label="t('app.tasks.readonlyOverlayLock')"
          />
          <Lock
            v-else-if="sourceReadonly"
            class="text-readonly size-4 shrink-0"
            data-testid="task-readonly-lock"
            :aria-label="t('app.tasks.readonlyLock')"
          />
          <Checkbox
            v-if="canOverlayEdit"
            :disabled="readOnly"
            :model-value="completed"
            :aria-label="completed ? t('app.tasks.incomplete') : t('app.tasks.complete')"
            class="duration-fast"
            :class="
              overdue &&
              !completed &&
              'border-warning bg-surface data-[state=checked]:border-primary'
            "
            @update:model-value="onChecked"
            @click.stop
          />
          <button
            type="button"
            class="flex min-w-0 flex-1 flex-wrap items-center gap-x-2 gap-y-0.5 py-1 text-left"
            @click="emit('open')"
          >
            <span
              class="text-content min-w-0 flex-[1_1_6rem] truncate text-sm"
              :class="completed && 'text-content-muted line-through'"
              :title="item.summary || undefined"
            >
              {{ titleText }}
            </span>
            <span
              v-if="project"
              class="text-content-muted max-w-28 truncate text-xs"
              :title="project"
              >{{ project }}</span
            >
            <span
              :class="rowTags.length > 2 ? 'flex min-w-0 max-w-[45%] flex-wrap gap-1' : 'contents'"
            >
              <Badge
                v-for="tag in rowTags"
                :key="tag.name"
                class="min-h-5 max-w-24 shrink-0 truncate px-1 text-xs"
                :variant="tag.color ? undefined : 'outline'"
                :style="tagBadgeStyle(tag.color ?? undefined)"
              >
                #{{ tag.name }}
              </Badge>
            </span>
            <Bell
              v-if="item.has_alarms"
              class="text-content-muted size-3 shrink-0"
              :aria-label="t('form.reminder.label')"
            />
            <span v-if="priorityLabel" class="shrink-0 text-xs" :class="priorityClass">{{
              priorityLabel
            }}</span>
            <span v-if="item.undated" class="sr-only">{{ t('app.tasks.dueNone') }}</span>
            <span
              v-else-if="dueLabel"
              class="text-xs tabular-nums"
              :class="overdue && !completed ? 'text-warning' : 'text-content-muted'"
            >
              {{ dueLabel }} {{ overdue }}
            </span>
          </button>
          <template v-if="canOrganize">
            <Button
              v-if="!item.is_recurring"
              size="icon-sm"
              variant="ghost"
              :aria-label="t('app.tasks.org.add')"
              :title="t('app.tasks.org.add')"
              @click="startChild"
              :disabled="readOnly"
              ><Plus
            /></Button>
            <Button
              size="icon-sm"
              variant="ghost"
              :aria-label="t('app.tasks.org.edit')"
              :title="t('app.tasks.org.edit')"
              @click="org?.edit(item)"
              ><FolderInput
            /></Button>
          </template>
        </div>
        <template #content>
          <div class="flex flex-col gap-0.5 text-left">
            <p class="line-clamp-2 font-semibold">{{ titleText }}</p>
            <p v-if="item.undated">{{ t('app.tasks.form.due') }}：{{ t('app.tasks.dueNone') }}</p>
            <p v-else-if="dueLabel">{{ t('app.tasks.form.due') }}：{{ dueLabel }} {{ overdue }}</p>
            <p v-if="item.collection_name" class="line-clamp-2">
              {{ t('app.tasks.filter.calendar') }}：{{ item.collection_name }}
            </p>
            <p v-if="tooltipTagsLine" class="line-clamp-2">
              {{ t('app.tasks.filter.tag') }}：{{ tooltipTagsLine }}
            </p>
            <p v-if="priorityLabel">{{ t('app.tasks.form.priority') }}：{{ priorityLabel }}</p>
            <p v-if="statusLabel">{{ t('app.calendar.editor.status') }}：{{ statusLabel }}</p>
          </div>
        </template>
      </FollowCursorInfo>
    </ItemContextMenu>
    <form
      v-if="draft"
      class="flex items-center gap-1 pb-2 pl-9 pr-2"
      @submit.prevent="submit"
      @keydown.esc.stop.prevent="cancelChild"
    >
      <Input
        ref="input"
        v-model="draft.summary"
        :disabled="draft.busy"
        :aria-label="t('app.tasks.org.child')"
        :placeholder="t('app.tasks.org.child')"
      />
      <Button type="submit" size="sm" :disabled="draft.busy || !draft.summary.trim()">{{
        t('app.tasks.org.add')
      }}</Button>
      <Button
        type="button"
        size="icon-sm"
        variant="ghost"
        :disabled="draft.busy"
        :aria-label="t('common.action.cancel')"
        @click="cancelChild"
        ><X
      /></Button>
    </form>
  </li>
</template>
