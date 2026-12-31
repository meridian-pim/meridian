<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { ListChecks, RefreshCw } from '@lucide/vue'
import { useI18n } from 'vue-i18n'
import { isApiError } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import {
  decideTimerConflict,
  fetchTimerConflicts,
  type TimerConflict,
  type TimerDecision,
} from '@/api/time'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogTrigger,
  DialogContent,
  DialogTitle,
  DialogDescription,
} from '@/components/ui/dialog'

const props = defineProps<{ userId: number; timeZone: string }>()
const { t, locale } = useI18n()
const client = useQueryClient()
const open = ref(false)
const history = ref(false)
const pages = ref(['0'])
const selection = ref<{ row: TimerConflict; decision: TimerDecision } | null>(null)
const saving = ref(false)
const message = ref('')
const panel = ref<HTMLElement>()
const query = useQuery({
  queryKey: computed(
    () => ['timer-conflicts', props.userId, pages.value.at(-1) ?? '0', history.value] as const,
  ),
  queryFn: ({ queryKey, signal }) => fetchTimerConflicts(queryKey[2], queryKey[3], signal),
  enabled: open,
  networkMode: 'always',
  retry: false,
  gcTime: 0,
})
const page = query.data
const current = computed(() => page.value?.current)
const c = (key: string, args: Record<string, string | number> = {}) =>
  t('app.time.conflicts.' + key, args)
const stamp = (iso: string) =>
  new Intl.DateTimeFormat(locale.value, {
    dateStyle: 'medium',
    timeStyle: 'medium',
    timeZone: props.timeZone,
  }).format(new Date(iso))

function showHistory(value: boolean) {
  history.value = value
  pages.value = ['0']
  message.value = ''
}
watch(open, (value) => {
  if (!value) {
    selection.value = null
    showHistory(false)
  }
})
async function select(next: typeof selection.value) {
  selection.value = next
  await nextTick()
  panel.value?.focus()
}
async function save() {
  const chosen = selection.value
  if (!chosen || saving.value) return
  saving.value = true
  try {
    await decideTimerConflict(chosen.row, chosen.decision)
    message.value = c(chosen.decision + 'Done')
  } catch (error) {
    message.value = c(isApiError(error) && error.status === 409 ? 'changed' : 'uncertain')
  } finally {
    // 丢确认也可能已提交，重新加载两侧。离线时不能把窗口锁在等待刷新状态。
    void client.invalidateQueries({ queryKey: queryKeys.time.all })
    void query.refetch()
    saving.value = false
    await select(null)
  }
}
function escape(e: KeyboardEvent) {
  if (saving.value || selection.value) e.preventDefault()
  if (!saving.value && selection.value) void select(null)
}
</script>

<template>
  <Dialog
    :open="open"
    @update:open="
      (value) => {
        if (!saving) open = value
      }
    "
  >
    <DialogTrigger as-child>
      <Button size="sm" variant="outline"><ListChecks />{{ c('entry') }}</Button>
    </DialogTrigger>
    <DialogContent class="gap-3 p-4 text-sm sm:max-w-xl sm:p-5" @escape-key-down="escape">
      <div class="min-w-0 pr-7">
        <DialogTitle>{{ c('title') }}</DialogTitle>
        <DialogDescription class="mt-1 text-xs">{{
          c('intro', { zone: timeZone })
        }}</DialogDescription>
      </div>
      <div
        ref="panel"
        class="grid min-w-0 gap-3 outline-none [overflow-wrap:anywhere]"
        tabindex="-1"
      >
        <div v-if="!selection" class="flex items-center gap-1">
          <Button
            size="sm"
            :variant="history ? 'ghost' : 'secondary'"
            :aria-pressed="!history"
            @click="showHistory(false)"
            >{{ c('pending') }}</Button
          >
          <Button
            size="sm"
            :variant="history ? 'secondary' : 'ghost'"
            :aria-pressed="history"
            @click="showHistory(true)"
            >{{ c('history') }}</Button
          >
          <Button
            size="icon-sm"
            class="ml-auto"
            variant="ghost"
            :aria-label="c('refresh')"
            @click="query.refetch()"
            ><RefreshCw
          /></Button>
        </div>
        <p v-if="message && !selection" role="status" class="text-sm font-medium">{{ message }}</p>
        <p v-if="query.isError.value && !selection" role="alert">{{ c('failed') }}</p>
        <p v-else-if="!page || (query.isFetching.value && !selection)">{{ t('common.loading') }}</p>
        <template v-else>
          <section v-if="!history" class="bg-muted rounded-md px-3 py-2">
            <h3 class="text-muted-foreground text-xs">{{ c('current') }}</h3>
            <template v-if="current">
              <p class="mt-1 font-medium">
                {{ current.task || c('unknown') }} · {{ c('state.' + current.state) }} · v{{
                  current.version
                }}
              </p>
              <p class="text-muted-foreground text-xs">
                {{ current.plugin_id }} ·
                {{
                  current.device_id === 'meridian'
                    ? 'Meridian'
                    : c('device', { id: current.device_id })
                }}
              </p>
              <p v-if="current.started_at" class="text-xs tabular-nums">
                {{ stamp(current.started_at)
                }}<template v-if="current.ended_at"> – {{ stamp(current.ended_at) }}</template>
              </p>
            </template>
            <p v-else>{{ c('idle') }}</p>
          </section>
          <p v-if="!page.items.length && !selection" class="py-6 text-center text-muted-foreground">
            {{ c(history ? 'noHistory' : 'empty') }}
          </p>
          <article
            v-for="row in selection ? [selection.row] : page.items"
            :key="row.id"
            class="grid min-w-0 gap-1 border-t pt-3"
          >
            <div class="flex flex-wrap items-baseline justify-between gap-x-2">
              <h3 class="font-semibold">{{ row.task || c('unknown') }}</h3>
              <span class="text-muted-foreground text-xs"
                >#{{ row.id }} · {{ row.plugin_id }} ·
                {{ c('device', { id: row.device_id }) }}</span
              >
            </div>
            <p class="tabular-nums">
              {{ c('action.' + row.action) }} · {{ stamp(row.occurred_at) }} ·
              {{ c('expected', { v: row.expected_version }) }}
            </p>
            <p class="text-muted-foreground text-xs">{{ c('reason.' + row.reason) }}</p>
            <p v-if="row.resolution" class="mt-1 font-medium">
              {{ c(row.resolution.decision + 'Done') }} · {{ stamp(row.resolution.resolved_at) }}
              <span v-if="row.resolution.version"> · v{{ row.resolution.version }}</span>
            </p>
            <template v-else-if="selection">
              <p class="my-2 font-medium">
                {{ c(selection.decision === 'apply' ? 'effect.' + row.action : 'keepEffect') }}
              </p>
              <div class="flex flex-wrap justify-end gap-2">
                <Button variant="outline" :disabled="saving" @click="select(null)">{{
                  t('common.action.cancel')
                }}</Button>
                <Button :disabled="saving" @click="save">{{
                  c('confirm' + selection.decision)
                }}</Button>
              </div>
            </template>
            <template v-else>
              <p v-if="row.blocked" class="text-xs">
                {{ c(row.blocked === 'authorization' ? 'revoked' : 'blocked') }}
              </p>
              <div class="mt-1 flex flex-wrap justify-end gap-2">
                <Button size="sm" variant="outline" @click="select({ row, decision: 'keep' })">{{
                  c('keep')
                }}</Button>
                <Button v-if="!row.blocked" size="sm" @click="select({ row, decision: 'apply' })">{{
                  c('apply')
                }}</Button>
              </div>
            </template>
          </article>
          <div
            v-if="!selection && (pages.length > 1 || page.next_after)"
            class="flex justify-end gap-2"
          >
            <Button
              size="sm"
              variant="outline"
              :disabled="pages.length === 1"
              @click="pages.pop()"
              >{{ c('prev') }}</Button
            >
            <Button
              v-if="page.next_after"
              size="sm"
              variant="outline"
              @click="pages.push(page.next_after)"
              >{{ c('next') }}</Button
            >
          </div>
        </template>
      </div>
    </DialogContent>
  </Dialog>
</template>
