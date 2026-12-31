<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'

import { fetchAdminSettings, fetchAdminSystem } from '@/api/admin'
import { queryKeys } from '@/api/queryKeys'
import { groupSettings } from '@/components/admin/settings'
import AdminPage from '@/components/admin/AdminPage.vue'
import { apiErrorMessage } from '@/components/admin/errors'
import {
  formatBytes,
  formatDateTime,
  formatInteger,
  formatUnknown,
} from '@/components/admin/format'
import ErrorState from '@/components/common/ErrorState.vue'
import ListSkeleton from '@/components/common/ListSkeleton.vue'
import { Button } from '@/components/ui/button'
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from '@/components/ui/accordion'

const { t, locale } = useI18n()

const systemQuery = useQuery({
  queryKey: queryKeys.admin.system,
  queryFn: ({ signal }) => fetchAdminSystem(signal),
})

const settingsQuery = useQuery({
  queryKey: queryKeys.admin.settings,
  queryFn: ({ signal }) => fetchAdminSettings(signal),
})

const system = computed(() => systemQuery.data.value)
const settingsGroups = computed(() => groupSettings(settingsQuery.data.value?.items ?? []))
const isPending = computed(() => systemQuery.isPending.value || settingsQuery.isPending.value)
const isFetching = computed(() => systemQuery.isFetching.value || settingsQuery.isFetching.value)
const isError = computed(() => systemQuery.isError.value || settingsQuery.isError.value)
const queryError = computed(() => systemQuery.error.value ?? settingsQuery.error.value)
const now = ref(Date.now())
let uptimeTimer: ReturnType<typeof setInterval> | undefined

onMounted(() => {
  uptimeTimer = setInterval(() => {
    now.value = Date.now()
  }, 1000)
})

onUnmounted(() => {
  if (uptimeTimer) clearInterval(uptimeTimer)
})

const uptime = computed(() => {
  if (!system.value) return '—'
  const start = new Date(system.value.started_at).getTime()
  if (Number.isNaN(start)) return '—'
  const totalSeconds = Math.max(0, Math.floor((now.value - start) / 1000))
  const days = Math.floor(totalSeconds / 86_400)
  const hours = Math.floor((totalSeconds % 86_400) / 3_600)
  const minutes = Math.floor((totalSeconds % 3_600) / 60)
  const seconds = totalSeconds % 60
  return t('admin.siteInfo.uptimeValue', { days, hours, minutes, seconds })
})

function displaySettingValue(value: string | number | boolean | null, secret: boolean): string {
  if (secret) return t('admin.siteInfo.secretHidden')
  if (value === null) return t('admin.siteInfo.noValue')
  if (typeof value === 'boolean') return value ? t('admin.common.yes') : t('admin.common.no')
  return String(value)
}

async function refetchAll(): Promise<void> {
  await Promise.all([systemQuery.refetch(), settingsQuery.refetch()])
}
</script>

<template>
  <AdminPage :title="t('admin.siteInfo.title')">
    <template #actions>
      <Button type="button" variant="outline" size="sm" :disabled="isFetching" @click="refetchAll">
        {{ t('admin.siteInfo.refresh') }}
      </Button>
    </template>

    <p class="text-content-muted max-w-3xl text-sm">{{ t('admin.siteInfo.description') }}</p>

    <ListSkeleton v-if="isPending" />
    <ErrorState
      v-else-if="isError"
      :message="apiErrorMessage(queryError, t('common.error.generic'))"
      @retry="refetchAll"
    />
    <template v-else-if="system && settingsQuery.data.value">
      <section>
        <h2 class="text-content text-base font-medium">{{ t('admin.siteInfo.runtime') }}</h2>
        <dl class="border-border-subtle mt-3 divide-y overflow-hidden rounded-lg border text-sm">
          <div class="flex flex-wrap justify-between gap-x-6 gap-y-1 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.siteInfo.uptime') }}</dt>
            <dd class="text-content tabular-nums">{{ uptime }}</dd>
          </div>
          <div class="flex flex-wrap justify-between gap-x-6 gap-y-1 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.siteInfo.startedAt') }}</dt>
            <dd class="text-content tabular-nums">
              {{ formatDateTime(system.started_at, locale) }}
            </dd>
          </div>
          <div class="flex flex-wrap justify-between gap-x-6 gap-y-1 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.siteInfo.version') }}</dt>
            <dd class="text-content">{{ system.version }}</dd>
          </div>
          <div class="flex flex-wrap justify-between gap-x-6 gap-y-1 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.siteInfo.baseUrl') }}</dt>
            <dd class="text-content min-w-0 break-all">{{ system.base_url }}</dd>
          </div>
          <div class="flex flex-wrap justify-between gap-x-6 gap-y-1 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.siteInfo.gitCommit') }}</dt>
            <dd class="text-content font-mono text-xs">
              {{ formatUnknown(system.build.git_commit, t('admin.common.unknown')) }}
            </dd>
          </div>
          <div class="flex flex-wrap justify-between gap-x-6 gap-y-1 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.siteInfo.commitOffset') }}</dt>
            <dd class="text-content tabular-nums">{{ system.build.commit_offset }}</dd>
          </div>
          <div class="flex flex-wrap justify-between gap-x-6 gap-y-1 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.siteInfo.buildTime') }}</dt>
            <dd class="text-content tabular-nums text-xs">
              {{ formatUnknown(system.build.build_time, t('admin.common.unknown')) }}
            </dd>
          </div>
        </dl>
      </section>

      <section>
        <h2 class="text-content text-base font-medium">{{ t('admin.siteInfo.data') }}</h2>
        <dl
          class="border-border-subtle mt-3 grid grid-cols-2 divide-y overflow-hidden rounded-lg border text-sm md:grid-cols-4"
        >
          <div class="flex justify-between gap-2 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.siteInfo.users') }}</dt>
            <dd class="tabular-nums">{{ formatInteger(system.counts.users, locale) }}</dd>
          </div>
          <div class="flex justify-between gap-2 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.siteInfo.activeUsers') }}</dt>
            <dd class="tabular-nums">{{ formatInteger(system.counts.active_users, locale) }}</dd>
          </div>
          <div class="flex justify-between gap-2 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.siteInfo.administrators') }}</dt>
            <dd class="tabular-nums">{{ formatInteger(system.counts.administrators, locale) }}</dd>
          </div>
          <div class="flex justify-between gap-2 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.siteInfo.resources') }}</dt>
            <dd class="tabular-nums">{{ formatInteger(system.counts.resources, locale) }}</dd>
          </div>
          <div class="flex justify-between gap-2 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.siteInfo.events') }}</dt>
            <dd class="tabular-nums">{{ formatInteger(system.counts.vevent, locale) }}</dd>
          </div>
          <div class="flex justify-between gap-2 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.siteInfo.tasks') }}</dt>
            <dd class="tabular-nums">{{ formatInteger(system.counts.vtodo, locale) }}</dd>
          </div>
          <div class="flex justify-between gap-2 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.siteInfo.contacts') }}</dt>
            <dd class="tabular-nums">{{ formatInteger(system.counts.vcard, locale) }}</dd>
          </div>
          <div class="flex justify-between gap-2 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.siteInfo.journals') }}</dt>
            <dd class="tabular-nums">{{ formatInteger(system.counts.vjournal, locale) }}</dd>
          </div>
          <div class="flex justify-between gap-2 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.system.collections') }}</dt>
            <dd class="tabular-nums">{{ formatInteger(system.counts.collections, locale) }}</dd>
          </div>
          <div class="flex justify-between gap-2 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.siteInfo.tombstones') }}</dt>
            <dd class="tabular-nums">{{ formatInteger(system.counts.tombstones, locale) }}</dd>
          </div>
          <div class="flex justify-between gap-2 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.siteInfo.versions') }}</dt>
            <dd class="tabular-nums">
              {{ formatInteger(system.counts.resource_versions, locale) }}
            </dd>
          </div>
        </dl>
      </section>

      <section>
        <h2 class="text-content text-base font-medium">{{ t('admin.siteInfo.database') }}</h2>
        <dl class="border-border-subtle mt-3 divide-y overflow-hidden rounded-lg border text-sm">
          <div class="flex flex-wrap justify-between gap-x-6 gap-y-1 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.siteInfo.databaseVersion') }}</dt>
            <dd class="text-content">{{ system.database.server_version }}</dd>
          </div>
          <div class="flex flex-wrap justify-between gap-x-6 gap-y-1 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.siteInfo.databaseSize') }}</dt>
            <dd class="text-content tabular-nums">
              {{ formatBytes(system.database.size_bytes, locale) }}
            </dd>
          </div>
          <div class="flex flex-wrap justify-between gap-x-6 gap-y-1 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.siteInfo.pool') }}</dt>
            <dd class="text-content tabular-nums">
              {{ system.database.checked_out }} / {{ system.database.pool_size }}
            </dd>
          </div>
          <div class="flex flex-wrap justify-between gap-x-6 gap-y-1 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.siteInfo.currentRevision') }}</dt>
            <dd class="text-content font-mono text-xs">
              {{ formatUnknown(system.migrations.current, t('admin.common.unknown')) }}
            </dd>
          </div>
          <div class="flex flex-wrap justify-between gap-x-6 gap-y-1 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.siteInfo.targetRevision') }}</dt>
            <dd class="text-content font-mono text-xs">
              {{ formatUnknown(system.migrations.head, t('admin.common.unknown')) }}
            </dd>
          </div>
          <div class="flex flex-wrap justify-between gap-x-6 gap-y-1 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.siteInfo.migrationStatus') }}</dt>
            <dd :class="system.migrations.behind ? 'text-warning' : 'text-success'">
              {{ system.migrations.behind ? t('admin.system.behind') : t('admin.system.upToDate') }}
            </dd>
          </div>
        </dl>
      </section>

      <section>
        <h2 class="text-content text-base font-medium">
          {{ t('admin.siteInfo.serverConfiguration') }}
        </h2>
        <dl class="border-border-subtle mt-3 divide-y overflow-hidden rounded-lg border text-sm">
          <div class="flex justify-between gap-4 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.siteInfo.databaseConfigured') }}</dt>
            <dd>
              {{
                system.server_config.database_configured
                  ? t('admin.siteInfo.configured')
                  : t('admin.siteInfo.notConfigured')
              }}
            </dd>
          </div>
          <div class="flex justify-between gap-4 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.siteInfo.appSecretConfigured') }}</dt>
            <dd>
              {{
                system.server_config.app_secret_configured
                  ? t('admin.siteInfo.configured')
                  : t('admin.siteInfo.notConfigured')
              }}
            </dd>
          </div>
          <div class="flex justify-between gap-4 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.siteInfo.autoMigrate') }}</dt>
            <dd>
              {{ system.server_config.auto_migrate ? t('admin.common.yes') : t('admin.common.no') }}
            </dd>
          </div>
          <div class="flex justify-between gap-4 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.siteInfo.schedulerEnabled') }}</dt>
            <dd>
              {{
                system.server_config.scheduler_enabled
                  ? t('admin.common.yes')
                  : t('admin.common.no')
              }}
            </dd>
          </div>
          <div class="flex justify-between gap-4 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.siteInfo.dbPreflight') }}</dt>
            <dd>
              {{ system.server_config.db_preflight ? t('admin.common.yes') : t('admin.common.no') }}
            </dd>
          </div>
          <div class="flex justify-between gap-4 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.siteInfo.logLevel') }}</dt>
            <dd class="text-content font-mono text-xs">{{ system.server_config.log_level }}</dd>
          </div>
          <div class="flex justify-between gap-4 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.siteInfo.logFormat') }}</dt>
            <dd class="text-content font-mono text-xs">{{ system.server_config.log_format }}</dd>
          </div>
          <div class="flex justify-between gap-4 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.siteInfo.devWatermark') }}</dt>
            <dd>
              {{
                system.server_config.dev_watermark ? t('admin.common.yes') : t('admin.common.no')
              }}
            </dd>
          </div>
          <div class="flex justify-between gap-4 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.siteInfo.pluginsDirectory') }}</dt>
            <dd>
              {{
                system.server_config.plugins_directory_configured
                  ? t('admin.siteInfo.configured')
                  : t('admin.siteInfo.notConfigured')
              }}
            </dd>
          </div>
          <div class="flex justify-between gap-4 px-4 py-3">
            <dt class="text-content-muted">{{ t('admin.system.restartStrategy') }}</dt>
            <dd class="text-content font-mono text-xs">{{ system.restart_strategy }}</dd>
          </div>
        </dl>
      </section>

      <section>
        <h2 class="text-content text-base font-medium">
          {{ t('admin.siteInfo.registryConfiguration') }}
        </h2>
        <p class="text-content-muted mt-1 text-sm">{{ t('admin.siteInfo.registryDescription') }}</p>
        <Button as-child variant="outline" size="sm" class="mt-2">
          <RouterLink :to="{ name: 'admin-settings' }">{{
            t('admin.siteInfo.editSettings')
          }}</RouterLink>
        </Button>
        <Accordion class="mt-3" type="multiple">
          <AccordionItem v-for="group in settingsGroups" :key="group.group" :value="group.group">
            <AccordionTrigger>{{ group.group }}</AccordionTrigger>
            <AccordionContent>
              <dl class="divide-border-subtle divide-y">
                <div v-for="setting in group.items" :key="setting.key" class="py-3">
                  <div class="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
                    <dt class="text-content font-medium">{{ setting.description }}</dt>
                    <span class="text-content-muted font-mono text-xs">{{ setting.key }}</span>
                  </div>
                  <div class="mt-2 grid gap-3 text-sm sm:grid-cols-2">
                    <div>
                      <dt class="text-content-muted">{{ t('admin.siteInfo.currentValue') }}</dt>
                      <dd class="text-content mt-1 break-all">
                        {{ displaySettingValue(setting.value, setting.secret) }}
                      </dd>
                    </div>
                    <div>
                      <dt class="text-content-muted">{{ t('admin.siteInfo.defaultValue') }}</dt>
                      <dd class="text-content mt-1 break-all">
                        {{ displaySettingValue(setting.default, setting.secret) }}
                      </dd>
                    </div>
                  </div>
                  <p v-if="setting.notes" class="text-content-muted mt-2 text-xs">
                    {{ setting.notes }}
                  </p>
                  <p class="text-content-muted mt-2 text-xs">
                    {{
                      setting.restart_required
                        ? t('admin.siteInfo.restartRequired')
                        : setting.takes_effect_immediately
                          ? t('admin.siteInfo.immediate')
                          : t('admin.siteInfo.applyAction')
                    }}
                  </p>
                </div>
              </dl>
            </AccordionContent>
          </AccordionItem>
        </Accordion>
      </section>
    </template>
  </AdminPage>
</template>
