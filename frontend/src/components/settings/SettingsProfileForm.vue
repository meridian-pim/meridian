<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { onBeforeRouteLeave } from 'vue-router'

import { ApiError } from '@/api/client'
import { updateMe, type AuthSessionOut, type MeUpdateIn } from '@/api/me'
import { TimezonePicker } from '@/components/form'
import { errorMessage, validationFields } from '@/components/settings/formErrors'
import { ISO_WEEK_STARTS, weekPreviewOrder, type WeekdayKey } from '@/components/settings/weekStart'
import { Button } from '@/components/ui/button'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Spinner } from '@/components/ui/spinner'
import { confirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'
import { useAuthStore } from '@/stores/auth'
import type { CurrentUser } from '@/api/types'

const { t } = useI18n()
const auth = useAuthStore()
const toasts = useToast()

const displayName = ref('')
const email = ref('')
const tzid = ref('UTC')
const weekStart = ref(1)
const reminderLead = ref(10)
const fieldErrors = ref<Record<string, string>>({})
const pending = ref(false)
const conflictDraft = ref<MeUpdateIn | null>(null)

function fromUser(user: CurrentUser | null): void {
  if (!user) return
  displayName.value = user.display_name
  email.value = user.email ?? ''
  tzid.value = user.default_tzid
  weekStart.value = user.week_start
  reminderLead.value = user.time_reminder_lead_minutes ?? 10
}

watch(
  () => auth.user,
  (user) => {
    if (pending.value) return
    fromUser(user)
  },
  { immediate: true },
)

const previewDays = computed(() => weekPreviewOrder(weekStart.value))

function weekdayLabel(key: WeekdayKey): string {
  return t(`app.settings.weekday.${key}`)
}

function emailOrNull(value: string | null | undefined): string | null {
  const trimmed = value?.trim() ?? ''
  return trimmed === '' ? null : trimmed
}

function isDirty(): boolean {
  const user = auth.user
  if (!user) return false
  return (
    displayName.value.trim() !== user.display_name ||
    emailOrNull(email.value) !== emailOrNull(user.email) ||
    tzid.value !== user.default_tzid ||
    weekStart.value !== user.week_start ||
    reminderLead.value !== (user.time_reminder_lead_minutes ?? 10)
  )
}

function bodyFromDraft(): MeUpdateIn {
  return {
    display_name: displayName.value.trim(),
    email: emailOrNull(email.value),
    default_tzid: tzid.value,
    week_start: weekStart.value,
    time_reminder_lead_minutes: reminderLead.value,
  }
}

async function reloadKeepingDraft(): Promise<void> {
  conflictDraft.value = bodyFromDraft()
  await auth.fetchMe()
  fromUser(auth.user)
}

function restoreConflict(): void {
  const draft = conflictDraft.value
  if (!draft) return
  displayName.value = draft.display_name ?? ''
  email.value = draft.email ?? ''
  if (draft.default_tzid) tzid.value = draft.default_tzid
  if (draft.week_start != null) weekStart.value = draft.week_start
  if (draft.time_reminder_lead_minutes != null) reminderLead.value = draft.time_reminder_lead_minutes
}

onBeforeRouteLeave(async () => {
  if (!isDirty()) return true
  return confirm({
    title: t('app.settings.unsavedTitle'),
    description: t('app.settings.unsavedBody'),
    confirmLabel: t('app.settings.leave'),
    cancelLabel: t('common.action.cancel'),
  })
})

async function onSave(): Promise<void> {
  fieldErrors.value = {}
  pending.value = true
  try {
    const session: AuthSessionOut = await updateMe(bodyFromDraft())
    auth.applySession(session)
    conflictDraft.value = null
    toasts.success(t('app.settings.profileSaved'))
  } catch (error) {
    fieldErrors.value = validationFields(error)
    if (error instanceof ApiError && error.isConflict) {
      toasts.conflict(t('common.error.conflict'), {
        label: t('common.action.reload'),
        onClick: () => {
          void reloadKeepingDraft()
        },
      })
      return
    }
    if (Object.keys(fieldErrors.value).length === 0) {
      toasts.error(errorMessage(error, t('common.error.generic')))
    }
  } finally {
    pending.value = false
  }
}
</script>

<template>
  <form class="flex flex-col gap-4" @submit.prevent="onSave">
    <h2 class="text-content text-base font-medium">{{ t('app.settings.profile') }}</h2>

    <div class="flex flex-col gap-1">
      <Label for="settings-username">{{ t('app.settings.username') }}</Label>
      <Input id="settings-username" :model-value="auth.user?.username ?? ''" disabled />
      <p class="text-content-muted text-xs">{{ t('app.settings.usernameHint') }}</p>
    </div>

    <div class="flex flex-col gap-1">
      <Label for="settings-display-name">{{ t('app.settings.displayName') }}</Label>
      <Input
        id="settings-display-name"
        v-model="displayName"
        :aria-invalid="Boolean(fieldErrors.display_name)"
        :aria-describedby="fieldErrors.display_name ? 'settings-display-name-error' : undefined"
        autocomplete="name"
      />
      <p v-if="fieldErrors.display_name" id="settings-display-name-error" class="text-danger text-xs" role="alert">{{ fieldErrors.display_name }}</p>
    </div>

    <div class="flex flex-col gap-1">
      <Label for="settings-email">{{ t('app.settings.email') }}</Label>
      <Input
        id="settings-email"
        v-model="email"
        type="email"
        :aria-invalid="Boolean(fieldErrors.email)"
        :aria-describedby="fieldErrors.email ? 'settings-email-error' : undefined"
        autocomplete="email"
      />
      <p v-if="fieldErrors.email" id="settings-email-error" class="text-danger text-xs" role="alert">{{ fieldErrors.email }}</p>
    </div>

    <TimezonePicker v-model="tzid" />
    <p v-if="fieldErrors.default_tzid" class="text-danger text-xs">{{ fieldErrors.default_tzid }}</p>

    <fieldset class="flex flex-col gap-2">
      <legend class="text-sm font-medium">{{ t('app.settings.weekStart') }}</legend>
      <div class="flex flex-wrap gap-2">
        <Button
          v-for="value in ISO_WEEK_STARTS"
          :key="value"
          type="button"
          size="sm"
          :variant="weekStart === value ? 'default' : 'outline'"
          @click="weekStart = value"
        >
          {{ t(`app.settings.weekStartOption.${value}`) }}
        </Button>
      </div>
      <p class="text-content-muted text-xs">{{ t('app.settings.weekStartPreview') }}</p>
      <div class="flex gap-1" data-week-preview>
        <span
          v-for="day in previewDays"
          :key="day"
          class="bg-surface-sunken text-content-muted flex size-8 items-center justify-center rounded-md text-xs"
        >
          {{ weekdayLabel(day) }}
        </span>
      </div>
      <p v-if="fieldErrors.week_start" class="text-danger text-xs">{{ fieldErrors.week_start }}</p>
    </fieldset>

    <div class="flex flex-col gap-1">
      <Label for="settings-reminder-lead">{{ t('app.settings.reminderLead') }}</Label>
      <Input
        id="settings-reminder-lead"
        v-model.number="reminderLead"
        type="number"
        min="0"
        max="1440"
      />
      <p class="text-content-muted text-xs">{{ t('app.settings.reminderLeadHint') }}</p>
    </div>

    <Collapsible v-if="conflictDraft" :default-open="true">
      <CollapsibleTrigger as-child>
        <Button type="button" variant="ghost" size="sm">{{ t('app.settings.yourChanges') }}</Button>
      </CollapsibleTrigger>
      <CollapsibleContent class="text-content-muted flex flex-col gap-1 py-2 text-xs">
        <p>{{ t('app.settings.yourChangesHint') }}</p>
        <p>{{ conflictDraft.display_name }}</p>
        <p>{{ conflictDraft.email }}</p>
        <p>{{ conflictDraft.default_tzid }}</p>
        <p v-if="conflictDraft.week_start">
          {{ t(`app.settings.weekStartOption.${conflictDraft.week_start}`) }}
        </p>
        <Button
          type="button"
          variant="outline"
          size="sm"
          class="mt-1 w-fit"
          data-testid="restore-profile-conflict"
          @click="restoreConflict"
        >
          {{ t('app.settings.restoreChanges') }}
        </Button>
      </CollapsibleContent>
    </Collapsible>

    <div>
      <Button type="submit" :disabled="pending">
        <Spinner v-if="pending" class="size-4" />
        {{ t('app.settings.saveProfile') }}
      </Button>
    </div>
  </form>
</template>
