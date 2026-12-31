<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { ArrowLeft, ArrowUpRight, ChevronRight, RefreshCw, Settings2 } from '@lucide/vue'
import { api, isApiError } from '@/api/client'
import type { components } from '@/api/generated/schema'
import ProjectTimeline from '@/components/plugins/ProjectTimeline.vue'
import ProjectBoard from '@/components/plugins/ProjectBoard.vue'
import ContentToolbar from '@/components/shell/ContentToolbar.vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Progress } from '@/components/ui/progress'
import {
  addDaysYmd,
  dayBoundsIso,
  eventDayKey,
  formatDateTimeLabel,
  todayInZone,
} from '@/lib/datetime'
import { useAuthStore } from '@/stores/auth'

type Page = components['schemas']['ProjectPageOut']
type RequestBody = components['schemas']['ProjectPageIn']
type Section = components['schemas']['PageSection']
const auth = useAuthStore()
const zone = computed(() => auth.user?.default_tzid || 'UTC')
const { t, locale } = useI18n()
const tr = (key: string) => t('app.projectPage.' + key)
const router = useRouter()
const route = useRoute()
const plugin = computed(() => String(route.params.plugin))
const project = computed(() => (route.params.project ? Number(route.params.project) : null))
const applied = computed(() => {
  const today = todayInZone(zone.value)
  return {
    from: String(route.query.from ?? addDaysYmd(today, -29)),
    through: String(route.query.through ?? today),
  }
})
const from = ref('')
const through = ref('')
const page = ref<Page>()
const boardOpen = computed(
  () => !!(project.value && page.value?.board && route.query.board === '1'),
)
const timelineOpen = computed(
  () =>
    !!(project.value && page.value?.timeline && !boardOpen.value && route.query.timeline === '1'),
)
const error = ref('')
const busy = ref(false)
const cursors = ref<string[]>(['0'])
let pending: AbortController | undefined

function duration(seconds: number) {
  const h = Math.floor(seconds / 3600)
  const m = Math.floor((seconds % 3600) / 60)
  return [h, m, seconds % 60].map((v) => String(v).padStart(2, '0')).join(':')
}
function destination(id?: number, section?: Section) {
  return {
    name: 'app-project-page',
    params: { plugin: plugin.value, project: id ? String(id) : '' },
    query: { ...applied.value, section },
  }
}
function applyWindow() {
  const target = destination(project.value ?? undefined, page.value?.section ?? undefined)
  target.query.from = from.value
  target.query.through = through.value
  if (timelineOpen.value) Object.assign(target.query, { timeline: '1' })
  if (router.resolve(target).fullPath === route.fullPath) refresh()
  else void router.replace(target)
}
function clear() {
  pending?.abort()
  page.value = undefined
  busy.value = false
}
async function load(openId?: string) {
  const selectedSection = page.value?.section
  clear()
  error.value = ''
  if (route.name !== 'app-project-page' || !auth.user || document.hidden) return
  const controller = new AbortController()
  pending = controller
  const section = route.query.section
  if (section != null && section !== 'tasks' && section !== 'events' && section !== 'time') {
    error.value = tr('unavailable')
    return
  }
  busy.value = true
  try {
    let body: RequestBody
    try {
      const start = dayBoundsIso(applied.value.from, zone.value).start
      const end = dayBoundsIso(applied.value.through, zone.value).end
      const diff = Date.parse(end) - Date.parse(start)
      if (!(diff > 0 && diff <= 366 * 86400000)) throw new Error()
      body = {
        start,
        end,
        project_id: project.value,
        section,
        after: cursors.value.at(-1) ?? '0',
        limit: 25,
      }
    } catch {
      error.value = tr('invalid')
      return
    }
    const fresh = await api.post<Page>(
      '/plugins/' + encodeURIComponent(plugin.value) + '/project-page',
      body,
      { signal: controller.signal, networkOnly: true },
    )
    if (controller.signal.aborted) return
    page.value = fresh
    if (!openId) return
    // 重新读取当前授权页，插件不能指定跳转路由或附加参数。
    const row = fresh.entries?.find((item) => item.id === openId)
    if (
      !row ||
      !fresh.section ||
      fresh.section !== selectedSection ||
      !Number.isSafeInteger(Number(openId))
    ) {
      error.value = tr('changed')
      return
    }
    const name = { tasks: 'app-tasks', events: 'app-calendar', time: 'app-time' }[fresh.section]
    const date =
      row.at && fresh.section !== 'tasks' ? eventDayKey(row.at, row.all_day, zone.value) : undefined
    await router.push({
      name,
      query: { id: row.id, date, view: fresh.section === 'events' ? 'day' : undefined },
    })
  } catch (e) {
    if (!controller.signal.aborted)
      error.value = isApiError(e) && e.status === 403 ? tr('permission') : tr('unavailable')
  } finally {
    if (!controller.signal.aborted) busy.value = false
  }
}
function turn(next?: string) {
  if (next) cursors.value.push(next)
  else if (cursors.value.length > 1) cursors.value.pop()
  void load()
}
function refresh() {
  from.value = applied.value.from
  through.value = applied.value.through
  void load()
}
watch(
  [() => route.fullPath, () => auth.user?.id, zone],
  () => {
    cursors.value = ['0']
    refresh()
  },
  { immediate: true },
)
let channel: BroadcastChannel | undefined
function visibility() {
  if (document.hidden) clear()
  else refresh()
}
onMounted(() => {
  if (typeof BroadcastChannel !== 'undefined') {
    channel = new BroadcastChannel('meridian-plugin-access')
    channel.onmessage = ({ data }) => {
      if (data === plugin.value) refresh()
    }
  }
  document.addEventListener('visibilitychange', visibility)
  window.addEventListener('pageshow', refresh)
  window.addEventListener('pagehide', clear)
})
onUnmounted(() => {
  clear()
  channel?.close()
  document.removeEventListener('visibilitychange', visibility)
  window.removeEventListener('pageshow', refresh)
  window.removeEventListener('pagehide', clear)
})
</script>
<template>
  <div class="flex min-h-0 min-w-0 flex-1 flex-col">
    <ContentToolbar>
      <Button as-child variant="ghost" size="sm"
        ><RouterLink :to="project ? destination() : { name: 'app-overview' }"
          ><ArrowLeft />{{ project ? tr('overview') : t('app.overview.title') }}</RouterLink
        ></Button
      >
      <h1 class="min-w-0 flex-1 truncate text-sm font-semibold">
        {{ page?.title ?? tr('title') }}
      </h1>
      <Button
        variant="ghost"
        size="icon"
        :aria-label="tr('refresh')"
        :title="tr('refresh')"
        :disabled="busy"
        @click="refresh"
        ><RefreshCw
      /></Button>
      <Button as-child variant="ghost" size="icon"
        ><RouterLink
          :to="{ name: 'app-plugin-settings-detail', params: { id: plugin } }"
          :aria-label="tr('settings')"
          :title="tr('settings')"
          ><Settings2 /></RouterLink
      ></Button>
    </ContentToolbar>
    <div class="min-h-0 flex-1 overflow-y-auto">
      <div
        :class="boardOpen || timelineOpen ? 'max-w-7xl' : 'max-w-4xl'"
        class="mx-auto grid min-w-0 gap-4 p-4 pb-24 text-sm sm:p-6 sm:pb-24 md:pb-6"
      >
        <h2 class="text-lg font-semibold [overflow-wrap:anywhere]">
          {{ project ? page?.projects[0]?.name : tr('overview') }}
        </h2>
        <form
          v-if="!boardOpen"
          class="flex flex-wrap items-end gap-2"
          @submit.prevent="applyWindow"
        >
          <label class="grid min-w-0 gap-1 text-xs"
            >{{ timelineOpen ? t('app.timeline.from') : tr('from')
            }}<Input v-model="from" type="date" required class="w-36"
          /></label>
          <label class="grid min-w-0 gap-1 text-xs"
            >{{ tr('through') }}<Input v-model="through" type="date" required class="w-36"
          /></label>
          <Button type="submit" variant="outline" :disabled="busy">{{ tr('apply') }}</Button>
          <span class="text-content-muted self-end py-2 text-xs">{{ zone }}</span>
        </form>
        <p v-if="error" role="alert" class="text-sm">
          {{ error }}
          <RouterLink
            class="underline"
            :to="{ name: 'app-plugin-settings-detail', params: { id: plugin } }"
            >{{ tr('settings') }}</RouterLink
          >
        </p>
        <p v-if="busy" role="status">{{ t('common.loading') }}</p>
        <template v-if="page">
          <template v-if="!boardOpen && !timelineOpen">
            <p class="text-content-muted text-xs">{{ tr(page.progress) }} · {{ tr('window') }}</p>
            <div class="divide-y rounded-lg border bg-surface">
              <component
                :is="!project && page.sections.length ? RouterLink : 'div'"
                v-for="metric in page.projects"
                :key="metric.id"
                :to="!project && page.sections.length ? destination(metric.id) : undefined"
                class="flex min-w-0 items-center gap-3 p-3 first:rounded-t-lg last:rounded-b-lg"
                :class="{ 'hover:bg-muted focus-visible:ring-2': !project && page.sections.length }"
              >
                <div
                  class="grid min-w-0 flex-1 grid-cols-[1fr_auto] gap-2 sm:grid-cols-[1fr_1fr_auto] sm:items-center sm:gap-6"
                >
                  <div class="min-w-0">
                    <div class="truncate font-semibold" :title="metric.name">
                      {{ project ? tr('current') : metric.name }}
                    </div>
                    <div class="mt-1 flex flex-wrap gap-x-3 text-xs text-content-muted">
                      <span v-if="metric.events != null"
                        >{{ tr('events') }} {{ metric.events }}</span
                      >
                      <span v-if="metric.recurring != null"
                        >{{ tr('recurring') }} {{ metric.recurring }}</span
                      >
                    </div>
                  </div>
                  <div v-if="metric.total != null" class="col-span-2 grid gap-1.5 sm:col-span-1">
                    <div class="flex justify-between gap-2 text-xs">
                      <span>{{ tr('completed') }}</span
                      ><span class="tabular-nums">{{ metric.completed }} / {{ metric.total }}</span>
                    </div>
                    <Progress
                      :aria-label="tr('completed')"
                      :model-value="
                        metric.total ? (100 * (metric.completed ?? 0)) / metric.total : 0
                      "
                    />
                  </div>
                  <div
                    v-if="metric.seconds != null"
                    class="col-start-2 row-start-1 grid justify-items-end gap-1 sm:col-start-3"
                  >
                    <span class="text-xs text-content-muted">{{ tr('actual') }}</span
                    ><strong class="tabular-nums">{{ duration(metric.seconds) }}</strong>
                  </div>
                </div>
                <ChevronRight
                  v-if="!project && page.sections.length"
                  class="size-4 shrink-0 text-content-muted"
                />
              </component>
            </div>
            <p v-if="!page.sections.length" class="text-content-muted">{{ tr('summaryOnly') }}</p>
          </template>
          <template v-if="project">
            <nav class="flex flex-wrap gap-1" :aria-label="tr('detail')">
              <Button
                v-for="kind in page.sections"
                :key="kind"
                as-child
                :variant="
                  !boardOpen && !timelineOpen && kind === page.section ? 'default' : 'outline'
                "
              >
                <RouterLink
                  :to="destination(project, kind)"
                  :aria-current="
                    !boardOpen && !timelineOpen && kind === page.section ? 'page' : undefined
                  "
                  >{{ tr(kind) }}</RouterLink
                >
              </Button>
              <Button v-if="page.board" as-child :variant="boardOpen ? 'default' : 'outline'">
                <RouterLink
                  :to="{
                    name: 'app-project-page',
                    params: { plugin, project: String(project) },
                    query: { ...applied, section: 'tasks', board: '1' },
                  }"
                  :aria-current="boardOpen ? 'page' : undefined"
                  >{{ t('app.board.title') }}</RouterLink
                >
              </Button>
              <Button v-if="page.timeline" as-child :variant="timelineOpen ? 'default' : 'outline'">
                <RouterLink
                  :to="{
                    name: 'app-project-page',
                    params: { plugin, project: String(project) },
                    query: { ...applied, timeline: '1' },
                  }"
                  :aria-current="timelineOpen ? 'page' : undefined"
                  >{{ t('app.timeline.title') }}</RouterLink
                >
              </Button>
            </nav>
            <ProjectBoard
              v-if="boardOpen"
              :key="plugin + ':' + project"
              :plugin="plugin"
              :project="project"
              :project-name="page.projects[0]?.name ?? ''"
              :zone="zone"
            />
            <ProjectTimeline
              v-else-if="timelineOpen"
              :key="route.fullPath"
              :plugin="plugin"
              :project="project"
              :project-name="page.projects[0]?.name ?? ''"
              :zone="zone"
              :first="applied.from"
              :last="applied.through"
            />
            <template v-else>
              <div class="divide-y">
                <button
                  v-for="item in page.entries"
                  :key="item.id"
                  class="flex min-h-12 w-full items-center gap-2 rounded px-2 py-2 text-left hover:bg-muted focus-visible:ring-2"
                  @click="load(item.id)"
                >
                  <span class="min-w-0 flex-1 [overflow-wrap:anywhere]"
                    >{{ item.title || t('app.overview.untitled')
                    }}<span class="mt-1 block text-xs text-content-muted"
                      >{{ item.completed != null ? tr(item.completed ? 'done' : 'pending') : '' }}
                      {{ item.recurring ? tr('series') : '' }}
                      {{
                        item.at
                          ? item.all_day
                            ? eventDayKey(item.at, true, zone)
                            : formatDateTimeLabel(item.at, locale, zone)
                          : ''
                      }}</span
                    ></span
                  >
                  <span v-if="item.seconds != null" class="tabular-nums">{{
                    duration(item.seconds)
                  }}</span>
                  <ArrowUpRight
                    class="size-4 shrink-0 text-content-muted"
                    :aria-label="tr('open')"
                  />
                </button>
                <p v-if="!page.entries?.length" class="py-4 text-content-muted">
                  {{ tr('empty') }}
                </p>
              </div>
              <div class="flex gap-2">
                <Button v-if="cursors.length > 1" variant="outline" @click="turn()">{{
                  tr('previous')
                }}</Button>
                <Button v-if="page.next_after" variant="outline" @click="turn(page.next_after)">{{
                  tr('next')
                }}</Button>
              </div>
            </template>
          </template>
        </template>
      </div>
    </div>
  </div>
</template>
