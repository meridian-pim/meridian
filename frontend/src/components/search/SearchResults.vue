<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { PluginSearchHitOut, SearchHitOut, SearchKind } from '@/api/search'
import { hitTo, pluginHitTo } from '@/components/search/hitTo'
import { Badge } from '@/components/ui/badge'
import { useAuthStore } from '@/stores/auth'

const props = withDefaults(
  defineProps<{
    events: SearchHitOut[]
    tasks: SearchHitOut[]
    contacts: SearchHitOut[]
    timeRecords?: SearchHitOut[]
    pluginHits?: PluginSearchHitOut[]
  }>(),
  {
    timeRecords: () => [],
    pluginHits: () => [],
  },
)

const { t, locale } = useI18n()
const auth = useAuthStore()

const groups = computed(() => {
  const items: { key: SearchKind; hits: SearchHitOut[] }[] = [
    { key: 'event', hits: props.events },
    { key: 'task', hits: props.tasks },
    { key: 'contact', hits: props.contacts },
    { key: 'time_record', hits: props.timeRecords },
  ]
  return items.filter((group) => group.hits.length > 0)
})

function titleOf(hit: SearchHitOut): string {
  const summary = hit.summary?.trim()
  return summary && summary.length > 0 ? summary : t('app.search.untitled')
}

function pluginTitleOf(hit: PluginSearchHitOut): string {
  const title = hit.title?.trim()
  return title && title.length > 0 ? title : t('app.search.untitled')
}

function whenOf(hit: SearchHitOut): string {
  if (!hit.instance_start) return ''
  const date = new Date(hit.instance_start)
  if (Number.isNaN(date.getTime())) return hit.instance_start
  return new Intl.DateTimeFormat(locale.value, {
    dateStyle: 'medium',
    timeStyle: 'short',
    timeZone: auth.user?.default_tzid || 'UTC',
  }).format(date)
}

const groupTitleKey: Record<SearchKind, string> = {
  event: 'app.search.group.events',
  task: 'app.search.group.tasks',
  contact: 'app.search.group.contacts',
  time_record: 'app.search.group.timeRecords',
}
</script>

<template>
  <div class="flex flex-col">
    <section v-for="group in groups" :key="group.key" class="border-border-subtle border-b last:border-b-0">
      <h2 class="text-content bg-surface-sunken px-4 py-2 text-xs font-medium">
        {{ t(groupTitleKey[group.key]) }}
      </h2>
      <ul>
        <li v-for="hit in group.hits" :key="`${hit.kind}:${hit.id}:${hit.instance_start ?? ''}`">
          <RouterLink
            :to="hitTo(hit, auth.user?.default_tzid ?? 'UTC')"
            :data-kind="hit.kind"
            class="hover:bg-surface-sunken flex h-10 items-center gap-3 px-4"
          >
            <Badge variant="outline">{{ t(`app.search.kind.${hit.kind}`) }}</Badge>
            <span class="text-content min-w-0 flex-1 truncate text-sm">{{ titleOf(hit) }}</span>
            <span v-if="hit.snippet" class="text-content-muted hidden max-w-64 truncate text-xs md:block">
              {{ hit.snippet }}
            </span>
            <span v-if="whenOf(hit)" class="text-content-muted shrink-0 text-xs tabular-nums">
              {{ whenOf(hit) }}
            </span>
          </RouterLink>
        </li>
      </ul>
    </section>
    <section v-if="pluginHits.length > 0" class="border-border-subtle border-b last:border-b-0">
      <h2 class="text-content bg-surface-sunken px-4 py-2 text-xs font-medium">
        {{ t('app.search.group.plugins') }}
      </h2>
      <ul>
        <li v-for="hit in pluginHits" :key="`${hit.plugin_id}:${hit.kind}:${hit.id}`">
          <RouterLink
            :to="pluginHitTo(hit)"
            :data-kind="hit.kind"
            class="hover:bg-surface-sunken flex h-10 items-center gap-3 px-4"
          >
            <Badge variant="outline">{{ t('app.search.pluginKind', { kind: hit.kind }) }}</Badge>
            <span class="text-content min-w-0 flex-1 truncate text-sm">{{ pluginTitleOf(hit) }}</span>
            <span v-if="hit.snippet" class="text-content-muted hidden max-w-64 truncate text-xs md:block">
              {{ hit.snippet }}
            </span>
          </RouterLink>
        </li>
      </ul>
    </section>
  </div>
</template>
