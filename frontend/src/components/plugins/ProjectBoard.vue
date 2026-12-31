<script setup lang="ts">
import { readOnly } from '@/lib/offlineAccess'
import { nextTick, onMounted, onUnmounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQueryClient } from '@tanstack/vue-query'
import {
  ArrowRightLeft,
  CheckCircle2,
  Circle,
  CircleDashed,
  CircleSlash,
  GripVertical,
  Lock,
  Repeat2,
} from '@lucide/vue'
import { api, isApiError } from '@/api/client'
import type { components } from '@/api/generated/schema'
import { invalidatePersonalData } from '@/api/queryKeys'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogTitle,
} from '@/components/ui/dialog'
import { eventDayKey, formatDateTimeLabel } from '@/lib/datetime'

type Board = components['schemas']['ProjectBoardOut']
type Card = components['schemas']['BoardCard']
type Status = components['schemas']['BoardStatus']
type Target = components['schemas']['BoardTarget']
type Picked = { card: Card; source: Status }
const props = defineProps<{ plugin: string; project: number; projectName: string; zone: string }>()
const { t, locale } = useI18n()
const tr = (key: string) => t('app.board.' + key)
const client = useQueryClient()
const endpoint = '/plugins/' + encodeURIComponent(props.plugin) + '/project-board'
const board = ref<Board>()
const notice = ref('')
const failed = ref(false)
const saving = ref(false)
const selection = ref<Picked>()
const target = ref<Target>()
const dragging = ref<Picked>()
const over = ref<Status>()
const panel = ref<HTMLElement>()
const icons = {
  'NEEDS-ACTION': Circle,
  'IN-PROCESS': CircleDashed,
  COMPLETED: CheckCircle2,
  CANCELLED: CircleSlash,
  OTHER: Lock,
}
const colors = {
  'NEEDS-ACTION': 'text-content-muted',
  'IN-PROCESS': 'text-primary',
  COMPLETED: 'text-emerald-600 dark:text-emerald-400',
  CANCELLED: 'text-content-muted',
  OTHER: 'text-content-muted',
}
const labels = {
  'NEEDS-ACTION': 'needsAction',
  'IN-PROCESS': 'inProcess',
  COMPLETED: 'completed',
  CANCELLED: 'cancelled',
} as const
function label(status: Status) {
  return status === 'OTHER' ? tr('other') : t('app.tasks.status.' + labels[status])
}
const pages: Record<string, number> = {}
const controller = new AbortController()
async function load() {
  failed.value = false
  board.value = undefined
  try {
    const body: components['schemas']['ProjectBoardIn'] = { project_id: props.project, pages }
    const data = await api.post<Board>(endpoint, body, {
      signal: AbortSignal.any([controller.signal, AbortSignal.timeout(20000)]),
      networkOnly: true,
    })
    if (controller.signal.aborted) return
    for (const column of data.columns) pages[column.status] = column.page
    board.value = data
  } catch {
    if (!controller.signal.aborted) failed.value = true
  }
}
async function turn(status: Status, page: number) {
  notice.value = ''
  pages[status] = page
  await load()
  await nextTick()
  focusColumn(status)
}
function focusColumn(status: Status) {
  const element = panel.value?.querySelector<HTMLElement>('[data-column="' + status + '"]')
  element?.focus({ preventScroll: true })
  element?.scrollIntoView({ block: 'start' })
}
onMounted(load)
onUnmounted(() => controller.abort())
function choose(card: Card, source: Status, next?: Target) {
  if (readOnly.value || saving.value || !card.targets.length) return
  notice.value = ''
  selection.value = { card, source }
  target.value = next
}
function dragStart(event: DragEvent, card: Card, source: Status) {
  if (readOnly.value || !event.dataTransfer || !card.targets.length || saving.value) {
    event.preventDefault()
    return
  }
  event.dataTransfer.effectAllowed = 'move'
  event.dataTransfer.setData('application/x-meridian-task', 'board')
  dragging.value = { card, source }
}
function dragEnd() {
  dragging.value = undefined
  over.value = undefined
}
function dragOver(event: DragEvent, status: Status) {
  if (dragging.value?.card.targets.some((item) => item === status)) {
    event.preventDefault()
    over.value = status
    if (event.dataTransfer) event.dataTransfer.dropEffect = 'move'
  } else over.value = undefined
}
function drop(status: Status) {
  const item = dragging.value
  dragEnd()
  const next = item?.card.targets.find((value) => value === status)
  if (item && next) choose(item.card, item.source, next)
}
async function submit() {
  const current = selection.value
  if (!current || !target.value || saving.value) return
  const body: components['schemas']['BoardMove'] = {
    project_id: props.project,
    id: current.card.id,
    revision: current.card.revision,
    target: target.value,
  }
  saving.value = true
  try {
    await api.post<void>(endpoint + '/status', body, {
      networkOnly: true,
      signal: AbortSignal.timeout(20000),
    })
    notice.value = t('app.board.saved', { id: body.id, status: label(body.target) })
  } catch (e) {
    notice.value =
      isApiError(e) && [401, 403, 404, 409, 412, 422].includes(e.status)
        ? tr('changed')
        : tr('uncertain')
  } finally {
    selection.value = undefined
    saving.value = false
    invalidatePersonalData(client)
    if (!controller.signal.aborted) {
      await load()
      await nextTick()
      panel.value?.focus()
    }
  }
}
</script>
<template>
  <div ref="panel" class="grid min-w-0 gap-3 outline-none" tabindex="-1">
    <p v-if="notice" role="status" class="font-medium">{{ notice }}</p>
    <div v-if="failed" role="alert" class="flex flex-wrap items-center gap-2">
      {{ tr('failed') }}<Button variant="outline" @click="load">{{ tr('retry') }}</Button>
    </div>
    <p v-else-if="!board" role="status">{{ t('common.loading') }}</p>
    <template v-else>
      <p class="text-xs text-content-muted">{{ board.writable ? tr('hint') : tr('readonly') }}</p>
      <div class="flex flex-wrap gap-1 lg:hidden">
        <Button
          v-for="column in board.columns"
          :key="column.status"
          variant="outline"
          size="sm"
          @click="focusColumn(column.status)"
          >{{ label(column.status) }} · {{ column.total }}</Button
        >
      </div>
      <div class="grid min-w-0 gap-3 lg:grid-cols-3">
        <section
          v-for="column in board.columns"
          :key="column.status"
          :data-column="column.status"
          :aria-label="label(column.status)"
          tabindex="-1"
          class="flex min-w-0 flex-col gap-2 rounded-lg border bg-muted/50 p-2 focus-visible:ring-2"
          :class="{ 'ring-2 ring-primary bg-primary/10': over === column.status }"
          @dragover="dragOver($event, column.status)"
          @drop.prevent="drop(column.status)"
        >
          <h3 class="flex items-center gap-2 px-1 py-1 font-semibold">
            <component :is="icons[column.status]" class="size-4" :class="colors[column.status]" />
            {{ label(column.status)
            }}<span class="ml-auto rounded bg-background px-2 text-xs tabular-nums">{{
              column.total
            }}</span>
          </h3>
          <div
            v-if="column.total > board.size"
            class="flex items-center justify-between gap-1 text-xs"
          >
            <Button
              size="sm"
              variant="ghost"
              :disabled="!column.page"
              @click="turn(column.status, column.page - 1)"
              >{{ t('app.projectPage.previous') }}</Button
            >
            <span class="tabular-nums"
              >{{ column.page * board.size + 1 }}–{{
                Math.min((column.page + 1) * board.size, column.total)
              }}
              / {{ column.total }}</span
            >
            <Button
              size="sm"
              variant="ghost"
              :disabled="(column.page + 1) * board.size >= column.total"
              @click="turn(column.status, column.page + 1)"
              >{{ t('app.projectPage.next') }}</Button
            >
          </div>
          <p
            v-if="column.total === 0"
            class="rounded-md border border-dashed p-5 text-center text-xs text-content-muted"
          >
            {{ tr('empty') }}
          </p>
          <div
            v-else
            class="grid min-w-0 content-start gap-2 lg:max-h-[calc(100dvh-23rem)] lg:overflow-y-auto lg:min-h-44"
          >
            <article
              v-for="card in column.cards"
              :key="card.id"
              :data-task="card.id"
              :draggable="!readOnly && card.targets.length > 0"
              class="grid min-w-0 content-start gap-2 rounded-md border bg-surface p-3 shadow-sm"
              :class="{
                'cursor-grab active:cursor-grabbing': card.targets.length,
                'opacity-60': dragging?.card.id === card.id,
              }"
              @dragstart="dragStart($event, card, column.status)"
              @dragend="dragEnd"
            >
              <div class="flex min-w-0 items-start gap-1.5">
                <GripVertical
                  v-if="!readOnly && card.targets.length"
                  class="mt-0.5 size-4 shrink-0 text-content-muted"
                />
                <span class="min-w-0 font-medium [overflow-wrap:anywhere]">{{
                  card.title || t('app.overview.untitled')
                }}</span>
              </div>
              <div
                v-if="card.parent_id"
                class="truncate text-xs text-content-muted"
                :title="card.parent_title ?? ''"
              >
                {{ tr('parent') }} #{{ card.parent_id }} ·
                {{ card.parent_title || t('app.overview.untitled') }}
              </div>
              <div v-if="card.due" class="text-xs text-content-muted">
                {{ tr('due') }}
                {{
                  card.all_day
                    ? eventDayKey(card.due, true, zone)
                    : formatDateTimeLabel(card.due, locale, zone)
                }}
              </div>
              <div class="flex min-w-0 items-center gap-1.5 text-xs text-content-muted">
                <span class="shrink-0 tabular-nums">#{{ card.id }}</span
                ><span class="min-w-0 flex-1 truncate" :title="card.calendar">{{
                  card.calendar
                }}</span>
                <Button
                  v-if="!readOnly && card.targets.length"
                  size="sm"
                  variant="outline"
                  class="h-9 text-foreground max-md:order-first"
                  :aria-label="tr('move') + ' #' + card.id"
                  @click="choose(card, column.status)"
                  ><ArrowRightLeft />{{ tr('move') }}</Button
                >
                <span v-else class="flex shrink-0 items-center gap-1"
                  ><Repeat2 v-if="card.recurring" class="size-3" /><Lock v-else class="size-3" />{{
                    card.recurring ? tr('series') : tr('locked')
                  }}</span
                >
              </div>
            </article>
          </div>
        </section>
      </div>
    </template>
    <Dialog
      :open="!!selection"
      @update:open="
        (value) => {
          if (!value && !saving) selection = undefined
        }
      "
    >
      <DialogContent v-if="selection" class="gap-3 p-4 sm:max-w-md" :show-close-button="!saving">
        <DialogTitle>{{ tr('move') }}</DialogTitle>
        <DialogDescription class="[overflow-wrap:anywhere]"
          >{{ projectName }} · {{ selection.card.calendar }} · #{{
            selection.card.id
          }}</DialogDescription
        >
        <p class="font-medium [overflow-wrap:anywhere]">
          {{ selection.card.title || t('app.overview.untitled') }}
        </p>
        <p class="text-sm">{{ tr('current') }} {{ label(selection.source) }}</p>
        <div class="flex flex-wrap gap-2">
          <Button
            v-for="option in selection.card.targets"
            :key="option"
            :disabled="saving"
            :aria-pressed="target === option"
            :variant="target === option ? 'default' : 'outline'"
            @click="target = option"
            >{{ label(option) }}</Button
          >
        </div>
        <p v-if="target" class="text-sm text-content-muted" role="status">
          {{
            tr(
              target === 'COMPLETED'
                ? 'finish'
                : selection.source === 'COMPLETED'
                  ? 'reopen'
                  : 'preserve',
            )
          }}
        </p>
        <DialogFooter>
          <Button variant="outline" :disabled="saving" @click="selection = undefined">{{
            t('common.action.cancel')
          }}</Button>
          <Button :disabled="readOnly || !target || saving" @click="submit">{{
            target ? t('app.board.confirm', { status: label(target) }) : tr('select')
          }}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  </div>
</template>
