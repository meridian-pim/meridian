<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuery } from '@tanstack/vue-query'

import { fetchOwnedResource, type AdminResourceOut } from '@/api/admin'
import { queryKeys } from '@/api/queryKeys'
import CopyButton from '@/components/admin/CopyButton.vue'
import { apiErrorMessage } from '@/components/admin/errors'
import { formatDateTime, formatInteger } from '@/components/admin/format'
import { resourceRawText } from '@/components/admin/resourceRaw'
import ErrorState from '@/components/common/ErrorState.vue'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'

const props = defineProps<{
  open: boolean
  resourceId: number | null
}>()

const emit = defineEmits<{
  'update:open': [open: boolean]
}>()

const { t, locale } = useI18n()

const queryEnabled = computed(() => props.open && props.resourceId != null)

const resourceQuery = useQuery({
  queryKey: computed(() =>
    props.resourceId == null
      ? queryKeys.personal.resources.detail(0)
      : queryKeys.personal.resources.detail(props.resourceId),
  ),
  queryFn: ({ signal }) => fetchOwnedResource(props.resourceId as number, signal),
  enabled: queryEnabled,
  staleTime: Infinity,
  gcTime: 0,
  refetchOnWindowFocus: false,
  refetchOnReconnect: false,
})

const resource = computed(() => resourceQuery.data.value ?? null)
const rawText = computed(() => (resource.value ? resourceRawText(resource.value) : ''))
const pending = computed(() => resourceQuery.isPending.value && queryEnabled.value)
const errored = computed(() => resourceQuery.isError.value && queryEnabled.value)

function onOpenChange(open: boolean): void {
  emit('update:open', open)
}

const rawFields = ['raw_ical', 'raw_vcard'] as const

function field(row: AdminResourceOut, key: (typeof rawFields)[number]): string | null {
  return row[key]
}
</script>

<template>
  <Dialog :open="open" @update:open="onOpenChange">
    <DialogContent class="z-overlay sm:max-w-3xl">
      <DialogHeader>
        <DialogTitle>{{ t('admin.resource.title') }}</DialogTitle>
        <DialogDescription>
          {{ resource ? resource.href : t('admin.resource.subtitle') }}
        </DialogDescription>
      </DialogHeader>
      <ErrorState
        v-if="errored"
        :message="apiErrorMessage(resourceQuery.error.value, t('common.error.generic'))"
        @retry="resourceQuery.refetch()"
      />
      <p v-else-if="pending" class="text-content-muted text-sm">{{ t('admin.common.loading') }}</p>
      <div v-else-if="resource" class="flex flex-col gap-4">
        <dl class="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-xs">
          <dt class="text-content-muted">{{ t('admin.resource.href') }}</dt>
          <dd class="font-mono break-all">{{ resource.href }}</dd>
          <dt class="text-content-muted">{{ t('admin.resource.etag') }}</dt>
          <dd class="font-mono">{{ resource.etag }}</dd>
          <dt class="text-content-muted">{{ t('admin.resource.versionCount') }}</dt>
          <dd class="tabular-nums">{{ formatInteger(resource.version_count, locale) }}</dd>
          <dt class="text-content-muted">{{ t('admin.resource.componentType') }}</dt>
          <dd class="font-mono">{{ resource.component_type }}</dd>
          <dt v-if="resource.deleted_at" class="text-content-muted">{{ t('admin.dav.deletedAt') }}</dt>
          <dd v-if="resource.deleted_at" class="tabular-nums">
            {{ formatDateTime(resource.deleted_at, locale) }}
          </dd>
        </dl>
        <section v-for="key in rawFields" :key="key">
          <template v-if="field(resource, key) != null">
            <div class="mb-2 flex items-center justify-between gap-2">
              <h3 class="text-content text-sm font-medium">{{ t(`admin.resource.${key}`) }}</h3>
              <CopyButton :value="field(resource, key) ?? ''" :label="t('admin.action.copy')" />
            </div>
            <pre
              class="bg-surface-sunken text-content max-h-[60vh] overflow-auto rounded-md p-3 font-mono text-xs whitespace-pre"
            >{{ field(resource, key) }}</pre>
          </template>
        </section>
        <p v-if="rawText === ''" class="text-content-muted text-xs">{{ t('admin.resource.empty') }}</p>
      </div>
    </DialogContent>
  </Dialog>
</template>
