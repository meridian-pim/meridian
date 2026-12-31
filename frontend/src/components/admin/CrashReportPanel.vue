<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuery } from '@tanstack/vue-query'

import { fetchAdminCrashReport, fetchAdminCrashReports } from '@/api/admin'
import { queryKeys } from '@/api/queryKeys'
import { apiErrorMessage } from '@/components/admin/errors'
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Skeleton } from '@/components/ui/skeleton'

const { t, locale } = useI18n()
const selectedId = ref('')
const list = useQuery({
  queryKey: queryKeys.admin.crashReports.list,
  queryFn: ({ signal }) => fetchAdminCrashReports(signal),
  gcTime: 0,
})
const detail = useQuery({
  queryKey: computed(() => queryKeys.admin.crashReports.detail(selectedId.value)),
  queryFn: ({ queryKey, signal }) => fetchAdminCrashReport(queryKey[2], signal),
  enabled: computed(() => !!selectedId.value),
  gcTime: 0,
})
const report = detail.data
const time = computed(
  () =>
    new Intl.DateTimeFormat(locale.value, {
      dateStyle: 'medium',
      timeStyle: 'medium',
    }),
)
</script>

<template>
  <section class="flex min-w-0 flex-col gap-3" :aria-label="t('admin.logs.crashes')">
    <div class="flex items-center justify-between gap-3">
      <p class="text-content-muted text-sm">{{ t('admin.logs.crash.retention') }}</p>
      <Button variant="outline" size="sm" :disabled="list.isFetching.value" @click="list.refetch()">
        {{ t('admin.common.emptyRefresh') }}
      </Button>
    </div>
    <Skeleton v-if="list.isPending.value" class="h-20 w-full" />
    <ErrorState
      v-else-if="list.isError.value"
      :message="apiErrorMessage(list.error.value, t('common.error.generic'))"
      @retry="list.refetch()"
    />
    <template v-else-if="list.data.value">
      <p v-if="!list.data.value.available" role="status" class="text-warning text-sm">
        {{ t('admin.logs.crash.unavailable') }}
      </p>
      <ul v-if="list.data.value.items.length" class="divide-y rounded-lg border">
        <li
          v-for="item in list.data.value.items"
          :key="item.id"
          class="flex items-center gap-3 p-4"
        >
          <div class="flex min-w-0 flex-1 flex-col gap-1.5 text-sm">
            <div class="flex flex-wrap items-baseline gap-x-3 gap-y-1">
              <span class="font-medium">{{ t(`admin.logs.crash.kind.${item.kind}`) }}</span>
              <code v-if="item.exception_type" class="text-content-muted text-sm break-all">
                {{ item.exception_type }}
              </code>
            </div>
            <div class="text-content-muted flex flex-wrap gap-x-4 gap-y-1 text-sm tabular-nums">
              <span>
                {{
                  t(
                    item.kind === 'unknown'
                      ? 'admin.logs.crash.detected'
                      : 'admin.logs.crash.occurred',
                  )
                }}
                <time :datetime="item.recorded_at">{{
                  time.format(new Date(item.recorded_at))
                }}</time>
              </span>
              <span class="break-all">{{ t('admin.system.version') }} {{ item.version }}</span>
            </div>
          </div>
          <Button variant="outline" size="sm" @click="selectedId = item.id">
            {{ t('admin.logs.viewDetail') }}
            <span class="sr-only"
              >{{ t(`admin.logs.crash.kind.${item.kind}`) }}
              {{ time.format(new Date(item.recorded_at)) }}</span
            >
          </Button>
        </li>
      </ul>
      <EmptyState
        v-else-if="list.data.value.available"
        :description="t('admin.logs.crash.empty')"
      />
    </template>
    <Dialog
      :open="!!selectedId"
      @update:open="
        (open) => {
          if (!open) selectedId = ''
        }
      "
    >
      <DialogContent class="grid-cols-1 sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>{{
            report ? t(`admin.logs.crash.kind.${report.kind}`) : t('admin.logs.crashes')
          }}</DialogTitle>
          <DialogDescription>
            {{
              report ? t('admin.system.version') + ' ' + report.version : t('admin.logs.crashes')
            }}
          </DialogDescription>
        </DialogHeader>
        <ErrorState
          v-if="detail.isError.value"
          :message="apiErrorMessage(detail.error.value, t('common.error.generic'))"
          @retry="detail.refetch()"
        />
        <template v-else-if="report">
          <dl class="grid min-w-0 gap-x-4 gap-y-1 text-sm sm:grid-cols-[auto_1fr] sm:gap-y-2">
            <template v-if="report.kind === 'unknown'">
              <dt class="text-content-muted">{{ t('admin.logs.crash.confirmed') }}</dt>
              <dd class="tabular-nums">{{ time.format(new Date(report.last_confirmed_at)) }}</dd>
            </template>
            <dt class="text-content-muted">
              {{
                t(
                  report.kind === 'unknown'
                    ? 'admin.logs.crash.detected'
                    : 'admin.logs.crash.occurred',
                )
              }}
            </dt>
            <dd class="tabular-nums">{{ time.format(new Date(report.recorded_at)) }}</dd>
            <template v-if="report.exception_type">
              <dt class="text-content-muted">{{ t('admin.logs.crash.exception') }}</dt>
              <dd class="font-mono break-all">{{ report.exception_type }}</dd>
            </template>
          </dl>
          <p v-if="report.kind === 'unknown'" class="text-content-muted text-sm">
            {{ t('admin.logs.crash.unexplained') }}
          </p>
          <div v-else class="flex min-w-0 flex-col gap-2">
            <h3 class="text-sm font-medium">{{ t('admin.logs.crash.stack') }}</h3>
            <pre
              v-if="report.stack.length"
              class="bg-muted rounded-md p-3 text-xs leading-5 break-all whitespace-pre-wrap"
              >{{ report.stack.join('\n') }}</pre>
            <p v-else class="text-content-muted text-sm">{{ t('admin.logs.crash.noStack') }}</p>
          </div>
        </template>
        <Skeleton v-else class="h-20 w-full" />
      </DialogContent>
    </Dialog>
  </section>
</template>
