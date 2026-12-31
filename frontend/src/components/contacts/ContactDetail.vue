<script setup lang="ts">
import { readOnly as offlineLocked } from '@/lib/offlineAccess'
import { computed, defineAsyncComponent } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'
import { ArrowLeft, History, Lock, Pencil, Trash2 } from '@lucide/vue'
import { useRouter } from 'vue-router'

import { fetchCalendars, isReadonlyCollection, type Collection } from '@/api/collections'
import { contactPhotoPath, type ContactDateIn, type ContactOut } from '@/api/contacts'
import { fetchEventOccurrences, type EventOccurrenceOut } from '@/api/events'
import { queryKeys } from '@/api/queryKeys'
import { calendarQuery } from '@/components/calendar/date'
import OtherInfoSection from '@/components/contacts/OtherInfoSection.vue'
import LinkedText from '@/components/common/LinkedText.vue'
import ResourceComments from '@/components/common/ResourceComments.vue'
import { loadMarkdownBody } from '@/components/form/markdown'
import {
  decodeTypeLabel,
  displayCustomFieldName,
  editableCustomFields,
  typeMapsFromI18n,
} from '@/components/contacts/fields'
import { contactInitials } from '@/components/contacts/grouping'
import { nextHighlightYmd } from '@/components/contacts/highlightDate'
import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { dayBoundsIso, todayInZone } from '@/lib/datetime'
import { useAuthStore } from '@/stores/auth'

const MarkdownBody = defineAsyncComponent(() => loadMarkdownBody())

const props = defineProps<{
  contact: ContactOut
  collection?: Collection
  showBack?: boolean
}>()

const emit = defineEmits<{
  edit: []
  delete: []
  history: []
  back: []
  filterTag: [tag: string]
}>()

const { t, locale } = useI18n()
const router = useRouter()
const auth = useAuthStore()
const timeZone = computed(() => auth.user?.default_tzid ?? 'UTC')
const types = computed(() => typeMapsFromI18n(t))
const readonly = computed(() => (props.collection ? isReadonlyCollection(props.collection) : false))
const customFields = computed(() => editableCustomFields(props.contact.custom_fields))
const phones = computed(() =>
  [...props.contact.phones].sort((a, b) => Number(b.preferred) - Number(a.preferred)),
)
const emails = computed(() =>
  [...props.contact.emails].sort((a, b) => Number(b.preferred) - Number(a.preferred)),
)
const photoSrc = computed(() =>
  props.contact.has_photo ? contactPhotoPath(props.contact.id, props.contact.etag) : undefined,
)

const calendarsQuery = useQuery({
  queryKey: queryKeys.collections.calendar,
  queryFn: ({ signal }) => fetchCalendars(signal),
  enabled: computed(() => props.contact.dates.length > 0),
})

function formatDate(item: ContactDateIn): string {
  const year = item.year ?? undefined
  const date = new Date(year ?? 2000, item.month - 1, item.day)
  return new Intl.DateTimeFormat(locale.value, {
    month: 'long',
    day: 'numeric',
    ...(year ? { year: 'numeric' } : {}),
  }).format(date)
}

function kindLabel(kind: ContactDateIn['kind']): string {
  return t(`app.contacts.dateKinds.${kind}`)
}

async function highlightsCollectionId(): Promise<number | undefined> {
  try {
    const page = calendarsQuery.data.value ?? (await calendarsQuery.refetch()).data
    return page?.items.find((item) => item.source_type === 'generated')?.id
  } catch {
    return undefined
  }
}

function matchHighlightId(
  occurrences: EventOccurrenceOut[],
  item: ContactDateIn,
  year: number,
  calendarId: number | undefined,
): number | null {
  const uid = props.contact.uid
  const pool =
    calendarId != null ? occurrences.filter((occ) => occ.collection_id === calendarId) : occurrences
  if (item.kind === 'birthday' || item.kind === 'anniversary') {
    const found = pool.find((occ) => occ.uid === `${item.kind}-${uid}-${year}`)?.id
    return typeof found === 'number' ? found : null
  }
  const matches = pool.filter((occ) => occ.uid?.startsWith(`customdate-${uid}`))
  const found = matches.length === 1 ? matches[0]?.id : undefined
  return typeof found === 'number' ? found : null
}

async function openInCalendar(item: ContactDateIn): Promise<void> {
  const tz = timeZone.value
  const ymd = nextHighlightYmd(item.month, item.day, todayInZone(tz))
  const year = Number(ymd.slice(0, 4))
  const calendarId = await highlightsCollectionId()
  let eventId: number | null = null
  try {
    const bounds = dayBoundsIso(ymd, tz)
    const occurrences = await fetchEventOccurrences({ start: bounds.start, end: bounds.end })
    eventId = matchHighlightId(occurrences, item, year, calendarId)
  } catch {
    // still jump to the day
  }
  const query = calendarQuery('day', ymd, eventId)
  void router.push({
    name: 'app-calendar',
    query: calendarId != null ? { ...query, calendar: String(calendarId) } : query,
  })
}
</script>

<template>
  <article class="flex h-full min-h-0 flex-col">
    <div class="flex flex-wrap items-center gap-2 px-4 py-2">
      <Button
        v-if="showBack"
        type="button"
        variant="ghost"
        size="icon-sm"
        :aria-label="t('app.contacts.back')"
        @click="emit('back')"
      >
        <ArrowLeft class="size-4" />
      </Button>
      <div class="ml-auto flex flex-wrap items-center gap-1">
        <Button
          type="button"
          variant="ghost"
          size="sm"
          :aria-label="t('app.contacts.history')"
          @click="emit('history')"
        >
          <History class="size-4" />
          <span class="hidden sm:inline">{{ t('app.contacts.history') }}</span>
        </Button>
        <Button type="button" size="sm" :disabled="offlineLocked || readonly" @click="emit('edit')">
          <Pencil class="size-4" />
          {{ t('app.contacts.edit') }}
        </Button>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          :disabled="offlineLocked || readonly"
          :aria-label="t('app.contacts.delete')"
          @click="emit('delete')"
        >
          <Trash2 class="size-4" />
          {{ t('app.contacts.delete') }}
        </Button>
        <span v-if="readonly" class="text-readonly flex items-center gap-1 text-xs">
          <Lock class="size-3" />
          {{ t('app.contacts.readonly') }}
        </span>
      </div>
    </div>

    <div class="min-h-0 flex-1 overflow-y-auto px-4 pb-8 [overflow-wrap:anywhere]">
      <div class="flex items-center gap-4 py-4">
        <Avatar class="size-16">
          <AvatarImage v-if="photoSrc" :src="photoSrc" :alt="contact.display_name ?? ''" />
          <AvatarFallback>{{ contactInitials(contact.display_name ?? contact.fn) }}</AvatarFallback>
        </Avatar>
        <div class="min-w-0">
          <h2 class="text-xl font-semibold">
            <LinkedText
              :text="contact.display_name || contact.fn || t('app.contacts.title')"
              resource-kind="contact"
            />
          </h2>
          <p v-if="collection?.name" class="text-content-muted text-sm">{{ collection.name }}</p>
          <p v-if="contact.job_title || contact.organization" class="text-content-muted text-sm">
            {{ [contact.job_title, contact.organization].filter(Boolean).join(' · ') }}
          </p>
          <p v-if="readonly" class="text-content-muted mt-1 text-xs">
            {{ t('app.contacts.readonlyHint') }}
          </p>
        </div>
      </div>

      <dl class="flex flex-col gap-3 text-sm">
        <template v-if="phones.length">
          <dt class="text-content-muted text-xs">{{ t('app.contacts.phone') }}</dt>
          <dd>
            <ul>
              <li v-for="(item, index) in phones" :key="`p-${index}`">
                <span class="text-content-muted mr-2 text-xs">{{
                  decodeTypeLabel(item.label, types.phone)
                }}</span>
                <a class="text-content" :href="`tel:${item.value}`">{{ item.value }}</a>
                <span v-if="item.preferred" class="text-content-muted ml-2 text-xs">{{
                  t('app.contacts.preferred')
                }}</span>
              </li>
            </ul>
          </dd>
        </template>
        <template v-if="emails.length">
          <dt class="text-content-muted text-xs">{{ t('app.contacts.email') }}</dt>
          <dd>
            <ul>
              <li v-for="(item, index) in emails" :key="`e-${index}`">
                <span class="text-content-muted mr-2 text-xs">{{
                  decodeTypeLabel(item.label, types.email)
                }}</span>
                <a class="text-content" :href="`mailto:${item.value}`">{{ item.value }}</a>
                <span v-if="item.preferred" class="text-content-muted ml-2 text-xs">{{
                  t('app.contacts.preferred')
                }}</span>
              </li>
            </ul>
          </dd>
        </template>
        <template v-if="contact.nickname">
          <dt class="text-content-muted text-xs">{{ t('app.contacts.nickname') }}</dt>
          <dd>{{ contact.nickname }}</dd>
        </template>
        <template v-if="contact.addresses.length">
          <dt class="text-content-muted text-xs">{{ t('app.contacts.address') }}</dt>
          <dd>
            <ul class="space-y-2">
              <li v-for="(item, index) in contact.addresses" :key="`a-${index}`">
                <span class="text-content-muted mr-2 text-xs">{{
                  decodeTypeLabel(item.label, types.address)
                }}</span>
                <span>{{
                  [item.street, item.locality, item.region, item.postal_code, item.country]
                    .filter(Boolean)
                    .join(', ')
                }}</span>
              </li>
            </ul>
          </dd>
        </template>
        <template v-if="contact.dates.length">
          <dt class="text-content-muted text-xs">{{ t('app.contacts.dates') }}</dt>
          <dd>
            <ul class="space-y-1">
              <li
                v-for="(item, index) in contact.dates"
                :key="`d-${index}`"
                class="flex flex-wrap items-center gap-2"
              >
                <span>{{ item.label || kindLabel(item.kind) }} · {{ formatDate(item) }}</span>
                <button type="button" class="text-brand text-xs" @click="openInCalendar(item)">
                  {{ t('app.contacts.openInCalendar') }}
                </button>
              </li>
            </ul>
          </dd>
        </template>
        <template v-if="contact.notes">
          <dt class="text-content-muted text-xs">{{ t('app.contacts.notes') }}</dt>
          <dd><MarkdownBody :text="contact.notes" /></dd>
        </template>
      </dl>

      <div v-if="contact.categories.length" class="mt-4 flex flex-wrap gap-1">
        <button
          v-for="tag in contact.categories"
          :key="tag"
          type="button"
          @click="emit('filterTag', tag.replace(/^#/, ''))"
        >
          <Badge variant="secondary" class="max-w-full whitespace-normal">{{
            tag.startsWith('#') ? tag : `#${tag}`
          }}</Badge>
        </button>
      </div>

      <dl
        v-if="customFields.length"
        class="mt-6 flex flex-col gap-2 text-sm"
        :aria-label="t('app.contacts.customFields')"
      >
        <div v-for="field in customFields" :key="field.key">
          <dt class="text-content-muted text-xs">{{ displayCustomFieldName(field.key) }}</dt>
          <dd>{{ field.value }}</dd>
        </div>
      </dl>

      <div class="mt-6">
        <OtherInfoSection :properties="contact.unstructured_properties" />
      </div>
      <ResourceComments class="mt-6" target-type="contact" :target-ref="contact.id" />
    </div>
  </article>
</template>
