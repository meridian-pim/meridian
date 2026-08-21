<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'

import { ApiError, isNetworkError } from '@/api/client'
import { completeSetup, fetchSetupStatus } from '@/api/setup'
import { TimezonePicker } from '@/components/form'
import { validationFields } from '@/components/settings/formErrors'
import { ISO_WEEK_STARTS } from '@/components/settings/weekStart'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Spinner } from '@/components/ui/spinner'
import { showNetworkErrorToast } from '@/composables/useToast'
import { useAuthStore } from '@/stores/auth'

const { t } = useI18n()
const router = useRouter()
const auth = useAuthStore()

const username = ref('')
const displayName = ref('')
const password = ref('')
const tzid = ref('UTC')
const weekStart = ref(1)
const baseUrl = ref('')
const submitting = ref(false)
const loading = ref(true)
const errorMessage = ref<string | null>(null)
const fieldErrors = ref<Record<string, string>>({})

const errorId = 'setup-error'

function browserTimeZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
  } catch {
    return 'UTC'
  }
}

onMounted(async () => {
  baseUrl.value = window.location.origin
  tzid.value = browserTimeZone()
  try {
    const status = await fetchSetupStatus()
    if (!status.needs_setup) {
      await router.replace({ name: 'login' })
      return
    }
    tzid.value = browserTimeZone() || status.defaults.tzid
    weekStart.value = status.defaults.week_start
    if (!baseUrl.value) baseUrl.value = status.defaults.base_url
  } catch (error) {
    errorMessage.value = messageFromError(error)
    if (isNetworkError(error)) showNetworkErrorToast(error.message)
  } finally {
    loading.value = false
  }
})

function messageFromError(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 429 || error.code === 'rate_limited') {
      return t('auth.setup.rateLimited')
    }
    if (error.code === 'setup_already_complete') {
      return error.message
    }
    return error.message
  }
  return t('common.error.generic')
}

async function onSubmit(): Promise<void> {
  if (submitting.value) return
  submitting.value = true
  errorMessage.value = null
  fieldErrors.value = {}
  try {
    const session = await completeSetup({
      username: username.value.trim(),
      password: password.value,
      display_name: displayName.value.trim() || undefined,
      tzid: tzid.value,
      week_start: weekStart.value,
      base_url: baseUrl.value.trim() || undefined,
    })
    auth.applySession(session)
    await router.replace('/app')
  } catch (error) {
    fieldErrors.value = validationFields(error)
    errorMessage.value = messageFromError(error)
    if (isNetworkError(error)) showNetworkErrorToast(error.message)
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div class="bg-surface flex h-dvh overflow-y-auto p-8">
    <Card class="m-auto w-full max-w-md shadow-raised">
      <CardHeader>
        <CardTitle class="text-xl font-semibold">{{ t('auth.setup.title') }}</CardTitle>
        <CardDescription>{{ t('auth.setup.description') }}</CardDescription>
      </CardHeader>
      <CardContent>
        <div v-if="loading" class="flex justify-center py-8">
          <Spinner />
        </div>
        <form v-else class="space-y-6" @submit.prevent="onSubmit">
          <p
            v-if="errorMessage"
            :id="errorId"
            class="text-danger text-xs"
            role="alert"
          >
            {{ errorMessage }}
          </p>

          <fieldset class="space-y-3">
            <legend class="text-content text-sm font-medium">{{ t('auth.setup.account') }}</legend>
            <div class="space-y-2">
              <Label for="setup-username">{{ t('auth.login.username') }}</Label>
              <Input
                id="setup-username"
                v-model="username"
                name="username"
                type="text"
                autocomplete="username"
                autocapitalize="none"
                spellcheck="false"
                autofocus
                :aria-invalid="Boolean(fieldErrors.username)"
                :aria-describedby="errorMessage ? errorId : undefined"
              />
            </div>
            <div class="space-y-2">
              <Label for="setup-display-name">{{ t('auth.setup.displayName') }}</Label>
              <Input
                id="setup-display-name"
                v-model="displayName"
                name="displayName"
                type="text"
                autocomplete="name"
                :aria-invalid="Boolean(fieldErrors.display_name)"
              />
            </div>
            <div class="space-y-2">
              <Label for="setup-password">{{ t('auth.setup.password') }}</Label>
              <Input
                id="setup-password"
                v-model="password"
                name="password"
                type="password"
                autocomplete="new-password"
                :aria-invalid="Boolean(fieldErrors.password)"
                :aria-describedby="errorMessage ? errorId : undefined"
              />
            </div>
          </fieldset>

          <fieldset class="space-y-3">
            <legend class="text-content text-sm font-medium">{{ t('auth.setup.instance') }}</legend>
            <TimezonePicker v-model="tzid" />
            <fieldset class="flex flex-col gap-2">
              <legend class="text-sm font-medium">{{ t('auth.setup.weekStart') }}</legend>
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
            </fieldset>
            <div class="space-y-2">
              <Label for="setup-base-url">{{ t('auth.setup.baseUrl') }}</Label>
              <Input
                id="setup-base-url"
                v-model="baseUrl"
                name="baseUrl"
                type="url"
                autocomplete="url"
                :aria-invalid="Boolean(fieldErrors.base_url)"
              />
              <p class="text-content-muted text-xs">{{ t('auth.setup.baseUrlHint') }}</p>
            </div>
          </fieldset>

          <Button type="submit" class="w-full" :disabled="submitting" :aria-busy="submitting">
            <Spinner v-if="submitting" />
            {{ t('auth.setup.submit') }}
          </Button>
        </form>
      </CardContent>
    </Card>
  </div>
</template>
