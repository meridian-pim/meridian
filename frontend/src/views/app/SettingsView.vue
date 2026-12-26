<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink, useRoute } from 'vue-router'

import { ApiError } from '@/api/client'
import { updateMe, type AuthSessionOut } from '@/api/me'
import type { CalendarOverlapMode, LocalePreference } from '@/api/types'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectLabel,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import SettingsPasswordForm from '@/components/settings/SettingsPasswordForm.vue'
import MyCredentialManagement from '@/components/settings/MyCredentialManagement.vue'
import HighlightsSettingsPanel from '@/components/settings/HighlightsSettingsPanel.vue'
import OverviewPrefsForm from '@/components/settings/OverviewPrefsForm.vue'
import ReminderSettingsPanel from '@/components/settings/ReminderSettingsPanel.vue'
import SettingsProfileForm from '@/components/settings/SettingsProfileForm.vue'
import SyncSettingsPanel from '@/components/settings/SyncSettingsPanel.vue'
import { errorMessage, validationFields } from '@/components/settings/formErrors'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { useToast } from '@/composables/useToast'
import { useAuthStore } from '@/stores/auth'
import {
  CALENDAR_SNAP_MINUTES_MAX,
  CALENDAR_SNAP_MINUTES_MIN,
  useUiStore,
  type BrandColor,
  type MotionLevel,
  type Theme,
} from '@/stores/ui'

const { t } = useI18n()
const auth = useAuthStore()
const ui = useUiStore()
const toasts = useToast()
const route = useRoute()
const section = computed(() => String(route.meta.settingsSection ?? 'appearance'))
const overlapModePending = ref(false)
const localePreferencePending = ref(false)
const overlapModeErrors = ref<Record<string, string>>({})
const calendarSnapMinutesDraft = ref(String(ui.calendarSnapMinutes))

const themes: { value: Theme; labelKey: string }[] = [
  { value: 'auto', labelKey: 'app.settings.theme.auto' },
  { value: 'light', labelKey: 'app.settings.theme.light' },
  { value: 'dark', labelKey: 'app.settings.theme.dark' },
]

const brandColors: { value: BrandColor; labelKey: string }[] = [
  { value: 'blue', labelKey: 'app.settings.brandColorOption.blue' },
  { value: 'violet', labelKey: 'app.settings.brandColorOption.violet' },
  { value: 'teal', labelKey: 'app.settings.brandColorOption.teal' },
  { value: 'green', labelKey: 'app.settings.brandColorOption.green' },
  { value: 'amber', labelKey: 'app.settings.brandColorOption.amber' },
  { value: 'rose', labelKey: 'app.settings.brandColorOption.rose' },
]

const motionLevels: { value: MotionLevel; labelKey: string }[] = [
  { value: 'minimal', labelKey: 'app.settings.motionLevelOption.minimal' },
  { value: 'balanced', labelKey: 'app.settings.motionLevelOption.balanced' },
  { value: 'expressive', labelKey: 'app.settings.motionLevelOption.expressive' },
]

const overlapModes: { value: CalendarOverlapMode; labelKey: string }[] = [
  { value: 'overlay', labelKey: 'app.settings.calendarOverlapModeOption.overlay' },
  { value: 'separate', labelKey: 'app.settings.calendarOverlapModeOption.separate' },
  { value: 'readable', labelKey: 'app.settings.calendarOverlapModeOption.readable' },
]

const localePreferences = [
  { value: 'auto', labelKey: 'app.settings.localeOption.auto' },
  { value: 'zh-CN', labelKey: 'app.settings.localeOption.zhCN' },
  { value: 'en-US', labelKey: 'app.settings.localeOption.enUS' },
] as const satisfies readonly { value: LocalePreference; labelKey: string }[]

const selectedOverlapMode = computed<CalendarOverlapMode>(() => {
  return auth.user?.calendar_overlap_mode ?? 'overlay'
})
const selectedLocalePreference = computed<LocalePreference>(
  () => auth.user?.locale_preference ?? 'auto',
)

const sections = [
  'appearance',
  'today',
  'highlights',
  'account',
  'security',
  'reminders',
  'sync',
  'plugins',
] as const

function sectionRoute(sectionName: (typeof sections)[number]): string {
  return sectionName === 'plugins' ? 'app-plugin-settings' : `app-settings-${sectionName}`
}

async function saveOverlapMode(value: unknown): Promise<void> {
  const mode = overlapModes.find((item) => item.value === value)?.value
  if (!mode || mode === selectedOverlapMode.value || overlapModePending.value) return

  overlapModeErrors.value = {}
  overlapModePending.value = true
  try {
    const session: AuthSessionOut = await updateMe({ calendar_overlap_mode: mode })
    auth.applySession(session)
    toasts.success(t('app.settings.calendarOverlapModeSaved'))
  } catch (error) {
    const fieldError = validationFields(error).calendar_overlap_mode
    overlapModeErrors.value = fieldError ? { calendar_overlap_mode: fieldError } : {}
    if (error instanceof ApiError && error.isConflict) {
      void auth.fetchMe()
      return
    }
    if (!fieldError) {
      toasts.error(errorMessage(error, t('common.error.generic')))
    }
  } finally {
    overlapModePending.value = false
  }
}

async function saveLocalePreference(value: unknown): Promise<void> {
  const preference = localePreferences.find((item) => item.value === value)?.value
  if (
    !preference ||
    preference === selectedLocalePreference.value ||
    localePreferencePending.value
  ) {
    return
  }

  localePreferencePending.value = true
  try {
    const session: AuthSessionOut = await updateMe({ locale_preference: preference })
    auth.applySession(session)
    toasts.success(t('app.settings.localeSaved'))
  } catch (error) {
    toasts.error(errorMessage(error, t('common.error.generic')))
  } finally {
    localePreferencePending.value = false
  }
}

function setBrandColor(value: unknown): void {
  const color = brandColors.find((item) => item.value === value)?.value
  if (color) ui.setBrandColor(color)
}

function setMotionLevel(value: unknown): void {
  const level = motionLevels.find((item) => item.value === value)?.value
  if (level) ui.setMotionLevel(level)
}

function updateTagCount(view: 'calendar' | 'list', value: string | number): void {
  const count = Number(value)
  if (!Number.isSafeInteger(count) || count < 1) return
  if (view === 'calendar') ui.setCalendarTagCount(count)
  else ui.setListTagCount(count)
}

function updateCalendarSnapMinutes(value: string | number): void {
  calendarSnapMinutesDraft.value = String(value)
  const minutes = Number(value)
  if (
    Number.isInteger(minutes) &&
    minutes >= CALENDAR_SNAP_MINUTES_MIN &&
    minutes <= CALENDAR_SNAP_MINUTES_MAX
  ) {
    ui.setCalendarSnapMinutes(minutes)
  }
}

function resetCalendarSnapMinutesDraft(): void {
  calendarSnapMinutesDraft.value = String(ui.calendarSnapMinutes)
}
</script>

<template>
  <section class="mx-auto flex w-full max-w-2xl flex-col gap-8 px-6 py-8">
    <h1 class="text-content text-xl font-semibold">{{ t('app.settings.title') }}</h1>

    <nav class="border-border-subtle flex flex-wrap gap-2 border-b pb-3" aria-label="Settings">
      <RouterLink
        v-for="item in sections"
        :key="item"
        :to="{ name: sectionRoute(item) }"
        class="rounded-md px-3 py-1.5 text-sm"
        :class="section === item ? 'bg-brand text-brand-contrast' : 'text-content-muted'"
        >{{
          t(item === 'sync' ? 'app.settings.section.sync.title' : `app.settings.section.${item}`)
        }}</RouterLink
      >
    </nav>

    <div v-if="section === 'appearance'">
      <h2 class="text-content text-base font-medium">{{ t('app.settings.appearance') }}</h2>
      <div class="mt-3 flex gap-2">
        <button
          v-for="item in themes"
          :key="item.value"
          type="button"
          class="border-border-subtle rounded-md border px-3 py-1.5 text-sm transition-colors"
          :class="
            ui.theme === item.value
              ? 'bg-brand text-brand-contrast border-transparent'
              : 'text-content-muted hover:text-content'
          "
          @click="ui.setTheme(item.value)"
        >
          {{ t(item.labelKey) }}
        </button>
      </div>
      <p class="text-content-muted mt-2 text-xs">{{ t('app.settings.appearanceHint') }}</p>
    </div>

    <fieldset v-if="section === 'appearance'" class="flex flex-col gap-3">
      <legend class="text-content text-base font-medium">
        {{ t('app.settings.brandColor') }}
      </legend>
      <p id="settings-brand-color-hint" class="text-content-muted text-xs">
        {{ t('app.settings.brandColorHint') }}
      </p>
      <ToggleGroup
        type="single"
        variant="outline"
        size="sm"
        :spacing="1"
        :model-value="ui.brandColor"
        :aria-label="t('app.settings.brandColor')"
        aria-describedby="settings-brand-color-hint"
        data-testid="settings-brand-color"
        class="w-full flex-wrap"
        @update:model-value="setBrandColor"
      >
        <ToggleGroupItem
          v-for="item in brandColors"
          :key="item.value"
          :value="item.value"
          :aria-label="t(item.labelKey)"
          class="gap-2"
        >
          <span
            class="size-3 shrink-0 rounded-full ring-1 ring-black/15 dark:ring-white/25"
            :style="{ backgroundColor: `var(--brand-option-${item.value})` }"
            aria-hidden="true"
          />
          <span>{{ t(item.labelKey) }}</span>
        </ToggleGroupItem>
      </ToggleGroup>
    </fieldset>

    <fieldset v-if="section === 'appearance'" class="flex flex-col gap-3">
      <legend class="text-content text-base font-medium">
        {{ t('app.settings.motionLevel') }}
      </legend>
      <p id="settings-motion-level-hint" class="text-content-muted text-xs">
        {{ t('app.settings.motionLevelHint') }}
      </p>
      <ToggleGroup
        type="single"
        variant="outline"
        size="sm"
        :spacing="1"
        :model-value="ui.motionLevel"
        :aria-label="t('app.settings.motionLevel')"
        aria-describedby="settings-motion-level-hint"
        data-testid="settings-motion-level"
        class="flex-wrap"
        @update:model-value="setMotionLevel"
      >
        <ToggleGroupItem v-for="item in motionLevels" :key="item.value" :value="item.value">
          {{ t(item.labelKey) }}
        </ToggleGroupItem>
      </ToggleGroup>
    </fieldset>

    <div v-if="section === 'appearance'" class="flex flex-col gap-2">
      <div class="flex max-w-md flex-col gap-2">
        <Label for="settings-locale-preference">
          {{ t('app.settings.localePreference') }}
        </Label>
        <Select
          :model-value="selectedLocalePreference"
          :disabled="localePreferencePending"
          @update:model-value="saveLocalePreference"
        >
          <SelectTrigger
            id="settings-locale-preference"
            class="w-full"
            aria-describedby="settings-locale-preference-hint"
          >
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectGroup>
              <SelectLabel>{{ t('app.settings.localePreference') }}</SelectLabel>
              <SelectItem v-for="item in localePreferences" :key="item.value" :value="item.value">
                {{ t(item.labelKey) }}
              </SelectItem>
            </SelectGroup>
          </SelectContent>
        </Select>
        <p id="settings-locale-preference-hint" class="text-content-muted text-xs">
          {{ t('app.settings.localePreferenceHint') }}
        </p>
        <p v-if="localePreferencePending" class="text-content-muted text-xs" aria-live="polite">
          {{ t('app.settings.localeSaving') }}
        </p>
      </div>
    </div>

    <fieldset v-if="section === 'appearance'" class="flex flex-col gap-3">
      <legend class="text-content text-base font-medium">
        {{ t('app.settings.calendarOverlapMode') }}
      </legend>
      <p id="settings-calendar-overlap-mode-hint" class="text-content-muted text-xs">
        {{ t('app.settings.calendarOverlapModeHint') }}
      </p>
      <ToggleGroup
        type="single"
        variant="outline"
        size="sm"
        :model-value="selectedOverlapMode"
        :disabled="overlapModePending"
        :aria-label="t('app.settings.calendarOverlapMode')"
        aria-describedby="settings-calendar-overlap-mode-hint"
        data-testid="settings-calendar-overlap-mode"
        @update:model-value="saveOverlapMode"
      >
        <ToggleGroupItem v-for="item in overlapModes" :key="item.value" :value="item.value">
          {{ t(item.labelKey) }}
        </ToggleGroupItem>
      </ToggleGroup>
      <p
        v-if="overlapModeErrors.calendar_overlap_mode"
        id="settings-calendar-overlap-mode-error"
        class="text-danger text-xs"
        role="alert"
      >
        {{ overlapModeErrors.calendar_overlap_mode }}
      </p>
    </fieldset>

    <fieldset v-if="section === 'appearance'" class="flex flex-col gap-3">
      <legend class="text-content text-base font-medium">
        {{ t('app.settings.calendarSnapMinutesTitle') }}
      </legend>
      <p id="settings-calendar-snap-minutes-hint" class="text-content-muted text-xs">
        {{ t('app.settings.calendarSnapMinutesHint') }}
      </p>
      <div class="flex flex-wrap items-center gap-3">
        <Label for="settings-calendar-snap-minutes">
          {{ t('app.settings.calendarSnapMinutesLabel') }}
        </Label>
        <Input
          id="settings-calendar-snap-minutes"
          type="number"
          min="1"
          max="30"
          step="1"
          class="w-24"
          :model-value="calendarSnapMinutesDraft"
          aria-describedby="settings-calendar-snap-minutes-hint"
          @update:model-value="updateCalendarSnapMinutes"
          @blur="resetCalendarSnapMinutesDraft"
        />
      </div>
    </fieldset>

    <fieldset
      v-if="section === 'appearance'"
      class="flex flex-col gap-3"
      aria-describedby="settings-tag-display-hint"
    >
      <legend class="text-content text-base font-medium">
        {{ t('app.settings.tagDisplay.title') }}
      </legend>
      <p id="settings-tag-display-hint" class="text-content-muted text-xs">
        {{ t('app.settings.tagDisplay.hint') }}
      </p>
      <div class="flex flex-col gap-3">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <Label for="settings-calendar-tag-count" class="text-sm">
            {{ t('app.settings.tagDisplay.calendar') }}
          </Label>
          <div class="flex items-center gap-3">
            <Input
              id="settings-calendar-tag-count"
              type="number"
              min="1"
              step="1"
              class="w-24"
              :model-value="ui.calendarTagCount"
              :disabled="ui.calendarTagsUnlimited"
              @update:model-value="updateTagCount('calendar', $event)"
            />
            <label class="flex cursor-pointer items-center gap-2 text-sm">
              <Checkbox
                :model-value="ui.calendarTagsUnlimited"
                @update:model-value="ui.setCalendarTagsUnlimited($event === true)"
              />
              <span>{{ t('app.settings.tagDisplay.unlimited') }}</span>
            </label>
          </div>
        </div>
        <div class="flex flex-wrap items-center justify-between gap-3">
          <Label for="settings-list-tag-count" class="text-sm">
            {{ t('app.settings.tagDisplay.list') }}
          </Label>
          <div class="flex items-center gap-3">
            <Input
              id="settings-list-tag-count"
              type="number"
              min="1"
              step="1"
              class="w-24"
              :model-value="ui.listTagCount"
              :disabled="ui.listTagsUnlimited"
              @update:model-value="updateTagCount('list', $event)"
            />
            <label class="flex cursor-pointer items-center gap-2 text-sm">
              <Checkbox
                :model-value="ui.listTagsUnlimited"
                @update:model-value="ui.setListTagsUnlimited($event === true)"
              />
              <span>{{ t('app.settings.tagDisplay.unlimited') }}</span>
            </label>
          </div>
        </div>
      </div>
    </fieldset>

    <OverviewPrefsForm v-if="section === 'today'" />

    <HighlightsSettingsPanel v-if="section === 'highlights'" />

    <ReminderSettingsPanel v-if="section === 'reminders'" />

    <SyncSettingsPanel v-if="section === 'sync'" />

    <div v-if="section === 'appearance'">
      <h2 class="text-content text-base font-medium">{{ t('app.tags.title') }}</h2>
      <p class="text-content-muted mt-2 text-xs">{{ t('app.tags.settingsHint') }}</p>
      <div class="mt-3 flex flex-wrap gap-2">
        <RouterLink :to="{ name: 'app-tags' }">{{ t('app.tags.manage') }}</RouterLink>
        <RouterLink :to="{ name: 'app-calendars' }">{{ t('app.calendar.manage.link') }}</RouterLink>
      </div>
    </div>

    <div v-if="section === 'plugins'">
      <h2 class="text-content text-base font-medium">{{ t('app.settings.plugins.title') }}</h2>
      <p class="text-content-muted mt-2 text-xs">{{ t('app.settings.plugins.hint') }}</p>
      <div class="mt-3 flex flex-wrap gap-2">
        <RouterLink :to="{ name: 'app-plugin-settings' }">{{
          t('app.settings.plugins.manage')
        }}</RouterLink>
      </div>
    </div>

    <SettingsProfileForm v-if="section === 'account'" />
    <div v-if="section === 'security'" class="flex flex-col gap-8">
      <SettingsPasswordForm />
      <MyCredentialManagement />
    </div>
  </section>
</template>
