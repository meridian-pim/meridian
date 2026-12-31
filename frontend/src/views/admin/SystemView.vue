<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { useMutation, useQuery } from '@tanstack/vue-query'

import { enqueueAdminRestart, fetchAdminSystem } from '@/api/admin'
import { queryKeys } from '@/api/queryKeys'
import AdminPage from '@/components/admin/AdminPage.vue'
import { apiErrorMessage } from '@/components/admin/errors'
import { formatBytes, formatInteger, formatUnknown } from '@/components/admin/format'
import ErrorState from '@/components/common/ErrorState.vue'
import ListSkeleton from '@/components/common/ListSkeleton.vue'
import { Button } from '@/components/ui/button'
import { confirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'

const { t, locale } = useI18n()
const toasts = useToast()

const {
  data: system,
  isPending,
  isError,
  error,
  refetch,
} = useQuery({
  queryKey: queryKeys.admin.system,
  queryFn: ({ signal }) => fetchAdminSystem(signal),
})

const { mutate: restart, isPending: restarting } = useMutation({
  mutationFn: enqueueAdminRestart,
  onSuccess: () => {
    toasts.success(t('admin.pendingRestart.queued'))
  },
  onError: (err) => {
    toasts.error(apiErrorMessage(err, t('common.error.generic')))
  },
})

async function onRestart(): Promise<void> {
  const ok = await confirm({
    title: t('admin.pendingRestart.confirmTitle'),
    description: t('admin.pendingRestart.confirmBody'),
    confirmLabel: t('common.action.restart'),
    destructive: true,
  })
  if (ok) restart()
}
</script>

<template>
  <AdminPage :title="t('admin.system.title')">
    <template #actions>
      <Button
        type="button"
        variant="destructive"
        size="sm"
        :disabled="restarting"
        @click="onRestart"
      >
        {{ t('admin.system.restart') }}
      </Button>
    </template>

    <ListSkeleton v-if="isPending" />
    <ErrorState
      v-else-if="isError"
      :message="apiErrorMessage(error, t('common.error.generic'))"
      @retry="refetch()"
    />
    <template v-else-if="system">
      <section class="grid gap-6 md:grid-cols-2">
        <dl class="border-border-subtle divide-y overflow-hidden rounded-lg border text-sm">
          <div class="flex justify-between gap-4 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.system.version') }}</dt>
            <dd class="text-content tabular-nums">{{ system.version }}</dd>
          </div>
          <div class="flex justify-between gap-4 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.system.baseUrl') }}</dt>
            <dd class="text-content min-w-0 truncate">{{ system.base_url }}</dd>
          </div>
          <div class="flex justify-between gap-4 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.system.restartStrategy') }}</dt>
            <dd class="text-content">{{ system.restart_strategy }}</dd>
          </div>
          <div class="flex justify-between gap-4 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.system.gitCommit') }}</dt>
            <dd class="text-content font-mono text-xs">
              {{ formatUnknown(system.build.git_commit, t('admin.common.unknown')) }}
            </dd>
          </div>
          <div class="flex justify-between gap-4 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.system.commitOffset') }}</dt>
            <dd class="text-content tabular-nums">{{ system.build.commit_offset }}</dd>
          </div>
          <div class="flex justify-between gap-4 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.system.buildTime') }}</dt>
            <dd class="text-content tabular-nums text-xs">
              {{ formatUnknown(system.build.build_time, t('admin.common.unknown')) }}
            </dd>
          </div>
        </dl>

        <dl class="border-border-subtle divide-y overflow-hidden rounded-lg border text-sm">
          <div class="flex justify-between gap-4 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.system.dbVersion') }}</dt>
            <dd class="text-content">{{ system.database.server_version }}</dd>
          </div>
          <div class="flex justify-between gap-4 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.system.pool') }}</dt>
            <dd class="text-content tabular-nums">
              {{
                t('admin.system.poolUsage', {
                  checked: formatInteger(system.database.checked_out, locale),
                  size: formatInteger(system.database.pool_size, locale),
                })
              }}
            </dd>
          </div>
          <div class="flex justify-between gap-4 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.system.dbSize') }}</dt>
            <dd class="text-content tabular-nums">
              {{ formatBytes(system.database.size_bytes, locale) }}
            </dd>
          </div>
          <div class="flex justify-between gap-4 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.system.currentRevision') }}</dt>
            <dd class="text-content font-mono text-xs">
              {{ formatUnknown(system.migrations.current, t('admin.common.unknown')) }}
            </dd>
          </div>
          <div class="flex justify-between gap-4 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.system.headRevision') }}</dt>
            <dd class="text-content font-mono text-xs">
              {{ formatUnknown(system.migrations.head, t('admin.common.unknown')) }}
            </dd>
          </div>
          <div class="flex justify-between gap-4 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.system.migrations') }}</dt>
            <dd :class="system.migrations.behind ? 'text-warning' : 'text-success'">
              {{ system.migrations.behind ? t('admin.system.behind') : t('admin.system.upToDate') }}
            </dd>
          </div>
        </dl>
      </section>

      <section>
        <h2 class="text-content text-base font-medium">{{ t('admin.system.counts') }}</h2>
        <dl
          class="border-border-subtle mt-3 grid grid-cols-2 divide-y overflow-hidden rounded-lg border text-sm md:grid-cols-4"
        >
          <div class="flex justify-between gap-2 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.system.resources') }}</dt>
            <dd class="tabular-nums">{{ formatInteger(system.counts.resources, locale) }}</dd>
          </div>
          <div class="flex justify-between gap-2 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.system.tombstones') }}</dt>
            <dd class="tabular-nums">{{ formatInteger(system.counts.tombstones, locale) }}</dd>
          </div>
          <div class="flex justify-between gap-2 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.system.versions') }}</dt>
            <dd class="tabular-nums">
              {{ formatInteger(system.counts.resource_versions, locale) }}
            </dd>
          </div>
          <div class="flex justify-between gap-2 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.system.collections') }}</dt>
            <dd class="tabular-nums">{{ formatInteger(system.counts.collections, locale) }}</dd>
          </div>
          <div class="flex justify-between gap-2 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.system.events') }}</dt>
            <dd class="tabular-nums">{{ formatInteger(system.counts.vevent, locale) }}</dd>
          </div>
          <div class="flex justify-between gap-2 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.system.tasks') }}</dt>
            <dd class="tabular-nums">{{ formatInteger(system.counts.vtodo, locale) }}</dd>
          </div>
          <div class="flex justify-between gap-2 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.system.contacts') }}</dt>
            <dd class="tabular-nums">{{ formatInteger(system.counts.vcard, locale) }}</dd>
          </div>
          <div class="flex justify-between gap-2 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.system.journals') }}</dt>
            <dd class="tabular-nums">{{ formatInteger(system.counts.vjournal, locale) }}</dd>
          </div>
        </dl>
      </section>
    </template>

    <Button as-child variant="outline" class="self-start" id="settings">
      <RouterLink :to="{ name: 'admin-settings' }">{{ t('admin.nav.settings') }}</RouterLink>
    </Button>
  </AdminPage>
</template>
