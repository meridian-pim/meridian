<script setup lang="ts">
import { computed, defineAsyncComponent, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { ChevronDown } from '@lucide/vue'

import type { ContactOut } from '@/api/contacts'
import AddressField from '@/components/contacts/AddressField.vue'
import ContactPhoto from '@/components/contacts/ContactPhoto.vue'
import CustomFieldsEditor from '@/components/contacts/CustomFieldsEditor.vue'
import DateField from '@/components/contacts/DateField.vue'
import MultiValueField from '@/components/contacts/MultiValueField.vue'
import OtherInfoSection from '@/components/contacts/OtherInfoSection.vue'
import {
  ADDRESS_TYPE_TOKENS,
  EMAIL_TYPE_TOKENS,
  PHONE_TYPE_TOKENS,
  draftHasExtraValues,
  type ContactDraft,
} from '@/components/contacts/fields'
import { loadMarkdownEditor } from '@/components/form'
import CollectionPicker from '@/components/form/CollectionPicker.vue'
import SmartTextInput from '@/components/form/SmartTextInput.vue'
import TagInput from '@/components/form/TagInput.vue'
import { Button } from '@/components/ui/button'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { searchMarkdownMentions } from '@/lib/markdown/searchMentions'
import { normalizeTagName } from '@/lib/tags'
import { useUiStore } from '@/stores/ui'

const MarkdownEditor = defineAsyncComponent(() => loadMarkdownEditor())

const draft = defineModel<ContactDraft>({ required: true })

const props = withDefaults(
  defineProps<{
    mode: 'create' | 'edit'
    contact?: ContactOut | null
    fnError?: string
    addressbookError?: string
    dateError?: string
    stash?: string
    submitting?: boolean
  }>(),
  { submitting: false },
)

const emit = defineEmits<{
  submit: []
}>()

const { t } = useI18n()
const ui = useUiStore()
const moreOpen = ref(false)

const phoneTypes = computed<Record<string, string>>(() =>
  Object.fromEntries(PHONE_TYPE_TOKENS.map((token) => [token, t(`app.contacts.types.${token}`)])),
)
const emailTypes = computed<Record<string, string>>(() =>
  Object.fromEntries(
    EMAIL_TYPE_TOKENS.map((token) => [token, t(`app.contacts.emailTypes.${token}`)]),
  ),
)
const addressTypes = computed<Record<string, string>>(() =>
  Object.fromEntries(
    ADDRESS_TYPE_TOKENS.map((token) => [token, t(`app.contacts.addressTypes.${token}`)]),
  ),
)

const phoneOptions = computed(() =>
  PHONE_TYPE_TOKENS.map((value) => ({ value, label: phoneTypes.value[value] ?? value })),
)
const emailOptions = computed(() =>
  EMAIL_TYPE_TOKENS.map((value) => ({ value, label: emailTypes.value[value] ?? value })),
)
const addressOptions = computed(() =>
  ADDRESS_TYPE_TOKENS.map((value) => ({ value, label: addressTypes.value[value] ?? value })),
)

const hasPhoto = computed(() => Boolean(props.contact?.has_photo) && !draft.value.removePhoto)

watch(
  () => [props.mode, props.mode === 'create' ? null : (props.contact?.id ?? null)] as const,
  () => {
    moreOpen.value = draftHasExtraValues(draft.value, hasPhoto.value)
  },
  { immediate: true },
)

watch(
  () => props.dateError,
  (err) => {
    if (err) moreOpen.value = true
  },
)

const stashOpen = computed({
  get: () => ui.expandedFormSections['contact.conflict'] ?? true,
  set: (value: boolean) => ui.setFormSectionExpanded('contact.conflict', value),
})

function onFormKeydown(event: KeyboardEvent): void {
  if (
    (event.metaKey || event.ctrlKey) &&
    (event.key === 'Enter' || event.key.toLowerCase() === 's')
  ) {
    event.preventDefault()
    if (!props.submitting) emit('submit')
  }
}

function onSubmit(): void {
  if (props.submitting) return
  emit('submit')
}

function onPendingPhoto(blob: Blob | null): void {
  draft.value = { ...draft.value, pendingPhoto: blob, removePhoto: false }
}

function onRemovePhoto(): void {
  draft.value = { ...draft.value, pendingPhoto: null, removePhoto: true }
}

function addSmartTag(name: string): void {
  const normalized = normalizeTagName(name)
  if (!normalized || draft.value.tags.some((item) => normalizeTagName(item) === normalized)) return
  draft.value = { ...draft.value, tags: [...draft.value.tags, name] }
}

function removeSmartTag(name: string): void {
  const normalized = normalizeTagName(name)
  draft.value = {
    ...draft.value,
    tags: draft.value.tags.filter((item) => normalizeTagName(item) !== normalized),
  }
}
</script>

<template>
  <form class="flex flex-col gap-4" @submit.prevent="onSubmit" @keydown="onFormKeydown">
    <Collapsible v-if="stash" v-model:open="stashOpen">
      <CollapsibleTrigger as-child>
        <Button type="button" variant="ghost" size="sm" class="w-full justify-between">
          {{ t('app.contacts.conflictYours') }}
          <ChevronDown class="size-4" />
        </Button>
      </CollapsibleTrigger>
      <CollapsibleContent>
        <p class="text-content-muted mb-2 text-xs">{{ t('app.contacts.conflictYoursHint') }}</p>
        <pre
          class="bg-surface-sunken text-content-muted rounded-md p-3 font-mono text-xs whitespace-pre-wrap"
          >{{ stash }}</pre>
      </CollapsibleContent>
    </Collapsible>

    <div class="flex flex-col gap-1">
      <Label for="contact-fn">{{ t('app.contacts.name') }}</Label>
      <SmartTextInput
        id="contact-fn"
        :model-value="draft.fn"
        :selected-tags="draft.tags"
        :placeholder="t('app.contacts.namePlaceholder')"
        :aria-invalid="Boolean(fnError)"
        :aria-describedby="fnError ? 'contact-fn-error' : undefined"
        @update:model-value="draft = { ...draft, fn: String($event) }"
        @blur="draft.fn = draft.fn.trim()"
        @tag="addSmartTag"
        @remove-tag="removeSmartTag"
      />
      <p v-if="fnError" id="contact-fn-error" class="text-danger text-xs" role="alert">
        {{ fnError }}
      </p>
    </div>

    <div v-if="mode === 'create'" class="flex flex-col gap-1">
      <CollectionPicker
        v-model="draft.addressbookId"
        kind="addressbook"
        mode="write"
        :invalid="Boolean(addressbookError)"
        :described-by="addressbookError ? 'contact-addressbook-error' : undefined"
      />
      <p
        v-if="addressbookError"
        id="contact-addressbook-error"
        class="text-danger text-xs"
        role="alert"
      >
        {{ addressbookError }}
      </p>
    </div>

    <div class="flex flex-col gap-1">
      <Label>{{ t('app.contacts.phone') }}</Label>
      <MultiValueField
        v-model="draft.phones"
        :type-options="phoneOptions"
        :add-label="t('app.contacts.addPhone')"
        value-type="tel"
      />
    </div>

    <TagInput v-model="draft.tags" />

    <Collapsible v-model:open="moreOpen">
      <CollapsibleTrigger as-child>
        <Button type="button" variant="ghost" size="sm" class="px-0" data-testid="contact-more">
          <ChevronDown class="size-4 transition-transform" :class="moreOpen && 'rotate-180'" />
          {{ moreOpen ? t('app.contacts.hideMore') : t('app.contacts.addMore') }}
        </Button>
      </CollapsibleTrigger>
      <CollapsibleContent class="flex flex-col gap-4">
        <ContactPhoto
          :name="draft.fn"
          :contact-id="contact?.id"
          :has-photo="hasPhoto"
          :etag="contact?.etag"
          :pending-photo="draft.pendingPhoto"
          :editable="true"
          @update:pending-photo="onPendingPhoto"
          @remove="onRemovePhoto"
        />

        <div class="flex flex-col gap-1">
          <Label>{{ t('app.contacts.email') }}</Label>
          <MultiValueField
            v-model="draft.emails"
            :type-options="emailOptions"
            :add-label="t('app.contacts.addEmail')"
            value-type="email"
          />
        </div>

        <div class="grid grid-cols-2 gap-3">
          <div class="flex flex-col gap-1">
            <Label>{{ t('app.contacts.organization') }}</Label>
            <Input
              :model-value="draft.organization"
              :aria-label="t('app.contacts.organization')"
              @update:model-value="draft = { ...draft, organization: String($event) }"
            />
          </div>
          <div class="flex flex-col gap-1">
            <Label>{{ t('app.contacts.jobTitle') }}</Label>
            <Input
              :model-value="draft.job_title"
              :aria-label="t('app.contacts.jobTitle')"
              @update:model-value="draft = { ...draft, job_title: String($event) }"
            />
          </div>
        </div>

        <div class="flex flex-col gap-1">
          <Label>{{ t('app.contacts.notes') }}</Label>
          <MarkdownEditor
            :model-value="draft.notes"
            :aria-label="t('app.contacts.notes')"
            :search-mentions="searchMarkdownMentions"
            @update:model-value="draft = { ...draft, notes: String($event) }"
          />
        </div>

        <div class="flex flex-col gap-1">
          <Label>{{ t('app.contacts.nickname') }}</Label>
          <Input
            :model-value="draft.nickname"
            :aria-label="t('app.contacts.nickname')"
            @update:model-value="draft = { ...draft, nickname: String($event) }"
          />
        </div>

        <fieldset class="flex flex-col gap-2">
          <legend class="text-sm font-medium">{{ t('app.contacts.structuredName') }}</legend>
          <div class="grid grid-cols-2 gap-2">
            <Input
              :model-value="draft.prefix"
              :placeholder="t('app.contacts.prefix')"
              :aria-label="t('app.contacts.prefix')"
              @update:model-value="draft = { ...draft, prefix: String($event) }"
            />
            <Input
              :model-value="draft.given_name"
              :placeholder="t('app.contacts.givenName')"
              :aria-label="t('app.contacts.givenName')"
              @update:model-value="draft = { ...draft, given_name: String($event) }"
            />
            <Input
              :model-value="draft.additional"
              :placeholder="t('app.contacts.additionalName')"
              :aria-label="t('app.contacts.additionalName')"
              @update:model-value="draft = { ...draft, additional: String($event) }"
            />
            <Input
              :model-value="draft.family_name"
              :placeholder="t('app.contacts.familyName')"
              :aria-label="t('app.contacts.familyName')"
              @update:model-value="draft = { ...draft, family_name: String($event) }"
            />
            <Input
              class="col-span-2"
              :model-value="draft.suffix"
              :placeholder="t('app.contacts.suffix')"
              :aria-label="t('app.contacts.suffix')"
              @update:model-value="draft = { ...draft, suffix: String($event) }"
            />
          </div>
        </fieldset>

        <div class="flex flex-col gap-1">
          <Label>{{ t('app.contacts.address') }}</Label>
          <AddressField v-model="draft.addresses" :type-options="addressOptions" />
        </div>

        <div class="flex flex-col gap-1">
          <Label>{{ t('app.contacts.dates') }}</Label>
          <DateField v-model="draft.dates" :error="dateError" />
        </div>

        <CustomFieldsEditor v-model="draft.customFields" />

        <OtherInfoSection v-if="contact" :properties="contact.unstructured_properties" />
      </CollapsibleContent>
    </Collapsible>
  </form>
</template>
