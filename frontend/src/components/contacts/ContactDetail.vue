<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { ArrowLeft, History, Lock, Pencil, Trash2 } from '@lucide/vue'
import { RouterLink } from 'vue-router'

import type { ContactDateIn, ContactOut } from '@/api/contacts'
import { contactPhotoPath } from '@/api/contacts'
import { isReadonlyCollection, type Collection } from '@/api/collections'
import OtherInfoSection from '@/components/contacts/OtherInfoSection.vue'
import LinkedText from '@/components/common/LinkedText.vue'
import { decodeTypeLabel, displayCustomFieldName, editableCustomFields, typeMapsFromI18n } from '@/components/contacts/fields'
import { contactInitials } from '@/components/contacts/grouping'
import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'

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
}>()

const { t, locale } = useI18n()
const types = computed(() => typeMapsFromI18n(t))
const readonly = computed(() => (props.collection ? isReadonlyCollection(props.collection) : false))
const customFields = computed(() => editableCustomFields(props.contact.custom_fields))
const photoSrc = computed(() =>
  props.contact.has_photo ? contactPhotoPath(props.contact.id, props.contact.etag) : undefined,
)

function formatDate(item: ContactDateIn): string {
  const year = item.year ?? undefined
  const date = new Date(year ?? 2000, item.month - 1, item.day)
  return new Intl.DateTimeFormat(locale.value, {
    month: 'long',
    day: 'numeric',
    ...(year ? { year: 'numeric' } : {}),
  }).format(date)
}

function calendarDate(item: ContactDateIn): string {
  const year = item.year ?? new Date().getFullYear()
  return `${year}-${String(item.month).padStart(2, '0')}-${String(item.day).padStart(2, '0')}`
}

function kindLabel(kind: ContactDateIn['kind']): string {
  return t(`app.contacts.dateKinds.${kind}`)
}
</script>

<template>
  <article class="flex h-full min-h-0 flex-col">
    <div class="flex items-center gap-2 px-4 py-2">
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
      <div class="ml-auto flex items-center gap-1">
        <Button
          type="button"
          variant="ghost"
          size="sm"
          :aria-label="t('app.contacts.history')"
          @click="emit('history')"
        >
          <History class="size-4" />
          {{ t('app.contacts.history') }}
        </Button>
        <template v-if="!readonly">
          <Button type="button" size="sm" @click="emit('edit')">
            <Pencil class="size-4" />
            {{ t('app.contacts.edit') }}
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            :aria-label="t('app.contacts.delete')"
            @click="emit('delete')"
          >
            <Trash2 class="size-4" />
            {{ t('app.contacts.delete') }}
          </Button>
        </template>
        <span v-else class="text-readonly flex items-center gap-1 text-xs">
          <Lock class="size-3" />
          {{ t('app.contacts.readonly') }}
        </span>
      </div>
    </div>

    <div class="min-h-0 flex-1 overflow-y-auto px-4 pb-8">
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
          <p v-if="contact.organization" class="text-content-muted text-sm">
            {{ contact.job_title ? `${contact.job_title} · ${contact.organization}` : contact.organization }}
          </p>
          <p v-if="readonly" class="text-content-muted mt-1 text-xs">{{ t('app.contacts.readonlyHint') }}</p>
        </div>
      </div>

      <dl class="flex flex-col gap-3 text-sm">
        <template v-if="contact.phones.length">
          <dt class="text-content-muted text-xs">{{ t('app.contacts.phone') }}</dt>
          <dd>
            <ul>
              <li v-for="(item, index) in contact.phones" :key="`p-${index}`">
                <span class="text-content-muted mr-2 text-xs">{{
                  decodeTypeLabel(item.label, types.phone)
                }}</span>
                <a class="text-content" :href="`tel:${item.value}`">{{ item.value }}</a>
              </li>
            </ul>
          </dd>
        </template>
        <template v-if="contact.emails.length">
          <dt class="text-content-muted text-xs">{{ t('app.contacts.email') }}</dt>
          <dd>
            <ul>
              <li v-for="(item, index) in contact.emails" :key="`e-${index}`">
                <span class="text-content-muted mr-2 text-xs">{{
                  decodeTypeLabel(item.label, types.email)
                }}</span>
                <a class="text-content" :href="`mailto:${item.value}`">{{ item.value }}</a>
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
              <li v-for="(item, index) in contact.dates" :key="`d-${index}`" class="flex items-center gap-2">
                <span>{{ item.label || kindLabel(item.kind) }} · {{ formatDate(item) }}</span>
                <RouterLink
                  class="text-brand text-xs"
                  :to="{ name: 'app-calendar', query: { view: 'day', date: calendarDate(item) } }"
                >
                  {{ t('app.contacts.openInCalendar') }}
                </RouterLink>
              </li>
            </ul>
          </dd>
        </template>
        <template v-if="contact.notes">
          <dt class="text-content-muted text-xs">{{ t('app.contacts.notes') }}</dt>
          <dd><LinkedText :text="contact.notes" resource-kind="contact" multiline /></dd>
        </template>
      </dl>

      <div v-if="contact.categories.length" class="mt-4 flex flex-wrap gap-1">
        <RouterLink
          v-for="tag in contact.categories"
          :key="tag"
          :to="{ name: 'app-contacts', query: { tag: tag.replace(/^#/, '') } }"
        >
          <Badge variant="secondary">{{ tag.startsWith('#') ? tag : `#${tag}` }}</Badge>
        </RouterLink>
      </div>

      <dl v-if="customFields.length" class="mt-6 flex flex-col gap-2 text-sm" :aria-label="t('app.contacts.customFields')">
        <div v-for="field in customFields" :key="field.key">
          <dt class="text-content-muted text-xs">{{ displayCustomFieldName(field.key) }}</dt>
          <dd>{{ field.value }}</dd>
        </div>
      </dl>

      <div class="mt-6">
        <OtherInfoSection :properties="contact.unstructured_properties" />
      </div>
    </div>
  </article>
</template>
