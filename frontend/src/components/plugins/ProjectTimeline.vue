<script setup lang="ts">
import { readOnly } from '@/lib/offlineAccess'
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import {
  ArrowUpRight,
  CalendarDays,
  CheckCircle2,
  Circle,
  Diamond,
  Pencil,
  Plus,
  RotateCcw,
} from '@lucide/vue'
import { api, isApiError } from '@/api/client'
import type { components } from '@/api/generated/schema'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogTitle,
} from '@/components/ui/dialog'
import { addDaysYmd, formatDateTimeLabel, todayInZone } from '@/lib/datetime'

type Row = components['schemas']['TimelineRow']
type Timeline = components['schemas']['TimelineOut']
type Query = components['schemas']['TimelineIn']
type Draft = components['schemas']['MilestoneIn']
const props = defineProps<{
  plugin: string
  project: number
  projectName: string
  zone: string
  first: string
  last: string
}>()
const router = useRouter()
const { t, locale } = useI18n()
const tr = (k: string) => t('app.timeline.' + k)
const pageLabel = (k: string) => t('app.projectPage.' + k)
const views = ['scheduled', 'milestones', 'unscheduled', 'series'] as const
const view = ref<Query['view']>('scheduled')
const data = ref<Timeline>()
const draft = ref<Draft>()
const notice = ref('')
const failed = ref(false)
const saving = ref(false)
const endpoint = '/plugins/' + encodeURIComponent(props.plugin) + '/project-timeline'
const controller = new AbortController()
const panel = ref<HTMLElement>()
const today = computed(() => todayInZone(props.zone))
const days = (ymd: string) => (Date.parse(ymd) - Date.parse(props.first)) / 86400000
const count = computed(() => days(props.last) + 1)
const ticks = computed(() => {
  const n = count.value < 9 ? Math.min(count.value, 3) : 5
  return Array.from({ length: n }, (_, i) =>
    Math.round((i * (count.value - 1)) / Math.max(1, n - 1)),
  )
})
function position(day: string) {
  return ((days(day) + 0.5) / count.value) * 100 + '%'
}
function bar(row: Row) {
  const start = Math.max(0, days(row.start!))
  const end = Math.min(count.value, days(row.end!) + 1)
  return {
    left: (100 * start) / count.value + '%',
    width: (100 * (end - start)) / count.value + '%',
  }
}
function timing(row: Row) {
  const label = (s: string) => formatDateTimeLabel(s, locale.value, props.zone)
  const start = row.start_at ? label(row.start_at) : row.start
  const end = row.end_at ? label(row.end_at) : row.end
  if (row.kind === 'milestones') return tr('target') + ' ' + end
  if (!start) return end ? tr('due') + ' ' + end : ''
  const suffix = end
    ? row.all_day && start === end
      ? ''
      : ' – ' + end
    : row.kind === 'tasks'
      ? ' · ' + tr('open')
      : ''
  return (row.all_day ? tr('allDay') + ' ' : '') + (end ? '' : tr('start') + ' ') + start + suffix
}
async function read(page = 0, open?: Row) {
  const body: Query = {
    project_id: props.project,
    first: props.first,
    last: props.last,
    view: view.value,
    page,
  }
  failed.value = false
  data.value = undefined
  try {
    const fresh = await api.post<Timeline>(endpoint, body, {
      networkOnly: true,
      signal: AbortSignal.any([controller.signal, AbortSignal.timeout(20000)]),
    })
    if (controller.signal.aborted) return
    data.value = fresh
    if (open) {
      const row = fresh.rows.find((r) => r.id === open.id && r.kind === open.kind)
      if (!row || row.kind === 'milestones' || !Number.isSafeInteger(Number(row.id))) {
        notice.value = pageLabel('changed')
        return
      }
      await router.push(
        row.kind === 'tasks'
          ? { name: 'app-tasks', query: { id: row.id } }
          : {
              name: 'app-calendar',
              query: { id: row.id, date: row.start ?? undefined, view: 'day' },
            },
      )
    }
  } catch {
    if (!controller.signal.aborted) {
      data.value = undefined
      failed.value = true
    }
  }
}
async function turn(next: Query['view'], page = 0) {
  view.value = next
  notice.value = ''
  await read(page)
  await nextTick()
  panel.value?.focus()
}
function edit(row?: Row) {
  if (readOnly.value || !data.value?.writable || saving.value) return
  draft.value = {
    project_id: props.project,
    id:
      row?.id ??
      Array.from(crypto.getRandomValues(new Uint8Array(16)), (n) =>
        n.toString(16).padStart(2, '0'),
      ).join(''),
    revision: row?.revision ?? 0,
    title: row?.title ?? '',
    target:
      row?.end ??
      (today.value >= props.first && today.value <= props.last ? today.value : props.last),
    done: row?.done ?? false,
  }
}
async function save() {
  if (
    readOnly.value ||
    !draft.value ||
    !data.value?.writable ||
    saving.value ||
    !draft.value.title.trim()
  )
    return
  saving.value = true
  const page = data.value.page
  try {
    await api.post<void>(endpoint + '/milestone', draft.value, {
      networkOnly: true,
      signal: AbortSignal.timeout(20000),
    })
    notice.value = tr('saved')
  } catch (e) {
    notice.value =
      isApiError(e) && [401, 403, 404, 409, 422].includes(e.status)
        ? pageLabel('changed')
        : tr('uncertain')
  } finally {
    saving.value = false
    draft.value = undefined
    if (!controller.signal.aborted) {
      await read(page)
      await nextTick()
      panel.value?.focus()
    }
  }
}
function nextMonth() {
  void router.push({
    name: 'app-project-page',
    params: { plugin: props.plugin, project: String(props.project) },
    query: { from: today.value, through: addDaysYmd(today.value, 29), timeline: '1' },
  })
}
onMounted(() => read())
onUnmounted(() => controller.abort())
</script>
<template>
  <section
    ref="panel"
    class="grid min-w-0 gap-3 outline-none"
    tabindex="-1"
    :aria-label="tr('title')"
  >
    <div class="flex flex-wrap items-center gap-2">
      <div class="flex flex-wrap gap-1 rounded-lg bg-muted p-1">
        <Button
          v-for="v in views"
          :key="v"
          size="sm"
          :variant="view === v ? 'outline' : 'ghost'"
          :aria-pressed="view === v"
          :disabled="!data"
          @click="turn(v)"
          >{{ tr(v) }}</Button
        >
      </div>
      <Button v-if="!readOnly && data?.writable" class="md:ml-auto" size="sm" @click="edit()"
        ><Plus />{{ tr('add') }}</Button
      >
    </div>
    <p v-if="notice" role="status">{{ notice }}</p>
    <p v-if="failed" role="alert">
      {{ tr('failed') }}
      <Button variant="outline" @click="read()">{{ t('app.board.retry') }}</Button>
    </p>
    <p v-else-if="!data" role="status">{{ t('common.loading') }}</p>
    <template v-else>
      <div class="flex flex-wrap items-center gap-2 text-xs text-content-muted">
        <span
          >{{ view === 'scheduled' ? tr('scope') : tr('outside')
          }}{{ view === 'series' ? ' · ' + tr('repeatHint') : '' }}</span
        >
        <Button v-if="view === 'scheduled'" size="sm" variant="link" @click="nextMonth">{{
          tr('next30')
        }}</Button>
        <div class="ml-auto flex items-center gap-1 tabular-nums">
          <Button v-if="data.page" size="sm" variant="ghost" @click="turn(view, data.page - 1)">{{
            pageLabel('previous')
          }}</Button>
          {{ data.total ? data.page * data.size + 1 : 0 }}–{{
            Math.min(data.total, (data.page + 1) * data.size)
          }}
          / {{ data.total }}
          <Button
            v-if="(data.page + 1) * data.size < data.total"
            size="sm"
            variant="ghost"
            @click="turn(view, data.page + 1)"
            >{{ pageLabel('next') }}</Button
          >
        </div>
      </div>
      <div class="min-w-0 divide-y rounded-lg border bg-surface">
        <div
          v-if="view === 'scheduled'"
          class="sticky top-0 z-10 grid items-center gap-1 rounded-t-lg border-b bg-muted px-3 py-2 text-xs md:grid-cols-[36%_1fr]"
        >
          <span class="font-medium">{{ first }} — {{ last }}</span>
          <div class="relative mx-4 h-5 tabular-nums text-content-muted">
            <span
              v-for="tick in ticks"
              :key="tick"
              class="absolute -translate-x-1/2 whitespace-nowrap"
              :style="{ left: position(addDaysYmd(first, tick)) }"
              >{{ addDaysYmd(first, tick).slice(5) }}</span
            >
          </div>
        </div>
        <p v-if="!data.total" class="p-6 text-center text-content-muted">
          {{ pageLabel('empty') }}
        </p>
        <article
          v-for="row in data.rows"
          :key="row.kind + row.id"
          class="grid min-w-0 scroll-mt-16 items-center gap-1 px-3 py-2"
          :class="view === 'scheduled' ? 'md:grid-cols-[36%_1fr]' : ''"
        >
          <div class="min-w-0">
            <div class="flex items-start gap-2">
              <component
                :is="
                  row.done
                    ? CheckCircle2
                    : row.kind === 'milestones'
                      ? Diamond
                      : row.kind === 'events'
                        ? CalendarDays
                        : Circle
                "
                class="mt-1 size-4 shrink-0"
                :class="
                  row.done
                    ? 'text-emerald-600 dark:text-emerald-400'
                    : row.kind === 'milestones'
                      ? 'text-amber-600 dark:text-amber-400'
                      : 'text-primary'
                "
              />
              <button
                v-if="row.kind !== 'milestones'"
                class="min-w-0 text-left font-medium [overflow-wrap:anywhere] hover:underline focus-visible:ring-2"
                :title="pageLabel('open')"
                @click="read(data.page, row)"
              >
                {{ row.title || t('app.overview.untitled') }} <ArrowUpRight class="inline size-3" />
              </button>
              <strong v-else class="min-w-0 [overflow-wrap:anywhere]">{{ row.title }}</strong>
              <Button
                v-if="row.kind === 'milestones' && data.writable && !readOnly"
                variant="ghost"
                size="icon"
                class="ml-auto size-9 shrink-0 max-md:order-first max-md:ml-0"
                :aria-label="tr('edit') + ' · ' + row.title"
                :title="tr('edit')"
                @click="edit(row)"
                ><Pencil
              /></Button>
            </div>
            <div class="ml-6 grid gap-0.5 text-xs text-content-muted">
              <span class="truncate"
                >{{
                  row.kind === 'milestones'
                    ? tr('milestone')
                    : pageLabel(row.kind) + ' · ' + row.calendar + ' #' + row.id
                }}{{ row.done ? ' · ' + tr('done') : '' }}</span
              >
              <span v-if="row.start || row.end">{{ timing(row) }}</span>
            </div>
          </div>
          <div v-if="view === 'scheduled'" class="relative mx-4 h-7" aria-hidden="true">
            <div class="absolute inset-x-0 top-1/2 border-t"></div>
            <div
              v-for="tick in ticks"
              :key="tick"
              class="absolute inset-y-0 border-l"
              :style="{ left: position(addDaysYmd(first, tick)) }"
            ></div>
            <div
              v-if="today >= first && today <= last"
              :title="tr('today')"
              class="absolute inset-y-0 border-l border-dashed border-primary"
              :style="{ left: position(today) }"
            ></div>
            <div
              v-if="row.start && row.end"
              class="absolute top-2 h-3 min-w-0.5 rounded-sm"
              :class="
                row.done
                  ? 'bg-emerald-500/70'
                  : row.kind === 'events'
                    ? 'bg-violet-500/70'
                    : 'bg-primary/70'
              "
              :style="bar(row)"
            ></div>
            <div
              v-if="row.kind !== 'events' && (row.end ?? row.start)! <= last"
              class="absolute top-2 size-3 -translate-x-1/2 border border-background"
              :class="
                row.done
                  ? 'rounded-full bg-emerald-500'
                  : row.kind === 'milestones'
                    ? 'rotate-45 bg-amber-500'
                    : 'rounded-full bg-primary'
              "
              :style="{ left: position((row.end ?? row.start)!) }"
            ></div>
            <div
              v-if="row.kind === 'events' && !row.end"
              class="absolute top-2 size-3 -translate-x-1/2 rounded-full bg-violet-500"
              :style="{ left: position(row.start!) }"
            ></div>
          </div>
        </article>
      </div>
    </template>
    <Dialog
      :open="!!draft"
      @update:open="
        (value) => {
          if (!value && !saving) draft = undefined
        }
      "
    >
      <DialogContent v-if="draft" class="gap-3 p-4 sm:max-w-sm" :show-close-button="!saving">
        <DialogTitle>{{ draft.revision ? tr('edit') : tr('add') }}</DialogTitle>
        <DialogDescription class="[overflow-wrap:anywhere]">{{ projectName }}</DialogDescription>
        <form class="grid min-w-0 gap-4" @submit.prevent="save">
          <label class="grid gap-1 text-sm"
            >{{ tr('name')
            }}<Input v-model="draft.title" required maxlength="160" :disabled="saving"
          /></label>
          <label class="grid gap-1 text-sm"
            >{{ tr('target')
            }}<Input v-model="draft.target" type="date" required :disabled="saving"
          /></label>
          <Button
            variant="outline"
            type="button"
            :aria-pressed="draft.done"
            :disabled="saving"
            @click="draft.done = !draft.done"
            ><component :is="draft.done ? RotateCcw : CheckCircle2" />{{
              draft.done ? tr('done') + ' · ' + tr('reopen') : tr('complete')
            }}</Button
          >
          <DialogFooter>
            <Button type="button" variant="outline" :disabled="saving" @click="draft = undefined">{{
              t('common.action.cancel')
            }}</Button>
            <Button
              type="submit"
              :disabled="readOnly || saving || !draft.title.trim() || !draft.target"
              >{{ tr('save') }}</Button
            >
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  </section>
</template>
