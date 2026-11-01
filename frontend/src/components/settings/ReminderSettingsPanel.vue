<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { isApiError } from '@/api/client'
import {
  fetchReminderSettings,
  patchReminderSettings,
  sendTestReminder,
  type ReminderSettings,
  type ReminderTypeSetting,
} from '@/api/reminders'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { Textarea } from '@/components/ui/textarea'
import { useToast } from '@/composables/useToast'

const { t } = useI18n()
const toasts = useToast()
const settings = ref<ReminderSettings | null>(null)
const loading = ref(true)
const saving = ref(false)
const testing = ref(false)
const error = ref('')
const testError = ref('')
const savedSnapshot = ref('')
const hasUnsavedChanges = computed(
  () => settings.value !== null && JSON.stringify(settings.value) !== savedSnapshot.value,
)
const hasEnabledProvider = computed(
  () => settings.value?.providers.some((provider) => provider.enabled) === true,
)

function variableSyntax(name: string): string {
  return `{{ ${name} }}`
}

function toggleProvider(type: ReminderTypeSetting, providerId: string, enabled: boolean): void {
  const selected = new Set(type.provider_ids)
  if (enabled) selected.add(providerId)
  else selected.delete(providerId)
  type.provider_ids = [...selected]
}

async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const loaded = await fetchReminderSettings()
    settings.value = loaded
    savedSnapshot.value = JSON.stringify(loaded)
  } catch (cause) {
    error.value = isApiError(cause) ? cause.message : t('common.error.generic')
  } finally {
    loading.value = false
  }
}

async function save(): Promise<void> {
  if (!settings.value || saving.value) return
  saving.value = true
  error.value = ''
  try {
    const saved = await patchReminderSettings(settings.value)
    settings.value = saved
    savedSnapshot.value = JSON.stringify(saved)
    toasts.success(t('app.settings.reminders.saved'))
  } catch (cause) {
    error.value = isApiError(cause) ? cause.message : t('common.error.generic')
  } finally {
    saving.value = false
  }
}

async function sendTest(): Promise<void> {
  if (
    !settings.value ||
    testing.value ||
    saving.value ||
    hasUnsavedChanges.value ||
    !hasEnabledProvider.value
  ) {
    return
  }
  testing.value = true
  testError.value = ''
  try {
    await sendTestReminder()
    toasts.success(t('app.settings.reminders.testQueued'))
  } catch (cause) {
    testError.value = isApiError(cause) ? cause.message : t('common.error.generic')
  } finally {
    testing.value = false
  }
}

onMounted(() => void load())
</script>

<template>
  <section class="flex flex-col gap-8">
    <header class="flex flex-col gap-2">
      <h2 class="text-content text-base font-medium">{{ t('app.settings.reminders.title') }}</h2>
      <p class="text-content-muted max-w-3xl text-sm leading-6">
        {{ t('app.settings.reminders.description') }}
      </p>
    </header>

    <div
      v-if="loading"
      class="flex flex-col gap-5"
      aria-busy="true"
      :aria-label="t('common.loading')"
    >
      <section class="border-border-subtle flex flex-col gap-4 border-y py-5">
        <Skeleton class="h-4 w-40" />
        <Skeleton class="h-3 w-64 max-w-full" />
        <Skeleton class="h-10 w-full" />
        <Skeleton class="h-10 w-full" />
      </section>
      <section class="flex flex-col gap-4">
        <Skeleton class="h-4 w-32" />
        <Skeleton class="h-3 w-56 max-w-full" />
        <Skeleton class="h-28 w-full" />
        <Skeleton class="h-28 w-full" />
      </section>
    </div>

    <div v-else-if="error && !settings" class="flex flex-col items-start gap-3" role="alert">
      <p class="text-danger text-sm">{{ error }}</p>
      <Button variant="outline" size="sm" @click="load">{{ t('common.action.retry') }}</Button>
    </div>

    <template v-else-if="settings">
      <section class="border-border-subtle border-y py-5">
        <div class="mb-3 flex flex-col gap-1">
          <h3 class="text-content text-sm font-semibold">
            {{ t('app.settings.reminders.providersTitle') }}
          </h3>
          <p class="text-content-muted text-sm leading-6">
            {{ t('app.settings.reminders.providersHint') }}
          </p>
          <p class="text-content-muted text-sm leading-6">
            {{ t('app.settings.reminders.browserPermissionHint') }}
          </p>
        </div>

        <p v-if="settings.providers.length === 0" class="text-content-muted py-3 text-sm">
          {{ t('app.settings.reminders.noProviders') }}
        </p>
        <ul v-else class="divide-border-subtle divide-y">
          <li v-for="provider in settings.providers" :key="provider.id" class="py-3">
            <label class="flex cursor-pointer items-start gap-3">
              <input
                v-model="provider.enabled"
                type="checkbox"
                :disabled="saving"
                class="accent-primary focus-visible:ring-ring mt-1 size-4 shrink-0 rounded focus-visible:ring-2 focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-50"
              />
              <span class="flex min-w-0 flex-col gap-1">
                <span class="text-content text-sm font-medium">{{ provider.name }}</span>
                <span class="text-content-muted text-sm leading-5">{{ provider.description }}</span>
              </span>
            </label>
          </li>
        </ul>

        <div class="mt-4 flex flex-col items-start gap-2">
          <Button
            variant="outline"
            size="sm"
            :disabled="saving || testing || hasUnsavedChanges || !hasEnabledProvider"
            @click="sendTest"
          >
            {{
              testing
                ? t('app.settings.reminders.sendingTest')
                : t('app.settings.reminders.sendTest')
            }}
          </Button>
          <p v-if="testError" class="text-danger text-sm" role="alert">{{ testError }}</p>
          <p class="text-content-muted text-sm leading-5">
            <template v-if="hasUnsavedChanges">
              {{ t('app.settings.reminders.testSaveFirst') }}
            </template>
            <template v-else-if="!hasEnabledProvider">
              {{ t('app.settings.reminders.testEnableFirst') }}
            </template>
            <template v-else>{{ t('app.settings.reminders.testHint') }}</template>
          </p>
        </div>
      </section>

      <section class="flex flex-col gap-5">
        <div class="flex flex-col gap-1">
          <h3 class="text-content text-sm font-semibold">
            {{ t('app.settings.reminders.typesTitle') }}
          </h3>
          <p class="text-content-muted text-sm leading-6">
            {{ t('app.settings.reminders.typesHint') }}
          </p>
        </div>

        <p v-if="settings.types.length === 0" class="text-content-muted text-sm">
          {{ t('app.settings.reminders.noTypes') }}
        </p>

        <article
          v-for="(type, index) in settings.types"
          :key="type.id"
          class="border-border-subtle"
          :class="index < settings.types.length - 1 ? 'border-b pb-6' : ''"
        >
          <div class="flex flex-wrap items-start justify-between gap-3">
            <div class="flex min-w-0 flex-col gap-1">
              <h4 class="text-content text-sm font-semibold">{{ type.name }}</h4>
              <p class="text-content-muted text-sm leading-5">{{ type.description }}</p>
            </div>
            <label
              class="text-content-muted inline-flex shrink-0 cursor-pointer items-center gap-2 text-sm"
            >
              <input
                v-model="type.enabled"
                type="checkbox"
                :disabled="saving"
                class="accent-primary focus-visible:ring-ring size-4 rounded focus-visible:ring-2 focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-50"
              />
              {{ t('app.settings.reminders.typeEnabled') }}
            </label>
          </div>

          <fieldset
            :disabled="!type.enabled || saving"
            class="mt-5 flex flex-col gap-5 disabled:opacity-60"
          >
            <legend class="sr-only">{{ type.name }}</legend>

            <div class="flex flex-col gap-2">
              <span class="text-content text-sm font-medium">
                {{ t('app.settings.reminders.providersForType') }}
              </span>
              <div class="flex flex-wrap gap-x-5 gap-y-2">
                <label
                  v-for="provider in settings.providers"
                  :key="provider.id"
                  class="text-content-muted inline-flex cursor-pointer items-center gap-2 text-sm"
                >
                  <input
                    type="checkbox"
                    :checked="type.provider_ids.includes(provider.id)"
                    :disabled="saving"
                    class="accent-primary focus-visible:ring-ring size-4 rounded focus-visible:ring-2 focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-50"
                    @change="
                      toggleProvider(type, provider.id, ($event.target as HTMLInputElement).checked)
                    "
                  />
                  {{ provider.name }}
                </label>
                <span v-if="settings.providers.length === 0" class="text-content-muted text-sm">
                  {{ t('app.settings.reminders.noProviders') }}
                </span>
              </div>
            </div>

            <div class="grid gap-4 lg:grid-cols-2">
              <label class="flex flex-col gap-2">
                <span class="text-content text-sm font-medium">
                  {{ t('app.settings.reminders.titleTemplate') }}
                </span>
                <Textarea v-model="type.title_template" rows="2" class="min-h-20 resize-y" />
              </label>
              <label class="flex flex-col gap-2">
                <span class="text-content text-sm font-medium">
                  {{ t('app.settings.reminders.bodyTemplate') }}
                </span>
                <Textarea v-model="type.body_template" rows="3" class="min-h-24 resize-y" />
              </label>
            </div>

            <div v-if="type.variables.length" class="bg-surface-sunken rounded-md px-3 py-3">
              <p class="text-content-muted mb-2 text-xs leading-5">
                {{ t('app.settings.reminders.templateHint') }}
              </p>
              <ul class="flex flex-wrap gap-x-4 gap-y-2">
                <li v-for="variable in type.variables" :key="variable.name" class="text-xs">
                  <code class="text-content rounded bg-surface px-1.5 py-0.5">{{
                    variableSyntax(variable.name)
                  }}</code>
                  <span class="text-content-muted ml-2">{{ variable.description }}</span>
                </li>
              </ul>
            </div>
          </fieldset>
        </article>
      </section>

      <div class="flex flex-col items-start gap-3 border-t border-border-subtle pt-5">
        <p v-if="error" class="text-danger text-sm" role="alert">{{ error }}</p>
        <Button :disabled="saving" @click="save">
          {{ saving ? t('app.settings.reminders.saving') : t('common.action.save') }}
        </Button>
      </div>
    </template>
  </section>
</template>
