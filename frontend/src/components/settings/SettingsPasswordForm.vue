<script setup lang="ts">
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { ApiError } from '@/api/client'
import { changeMyPassword } from '@/api/me'
import { errorMessage, validationFields } from '@/components/settings/formErrors'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Spinner } from '@/components/ui/spinner'
import { useToast } from '@/composables/useToast'
import { useAuthStore } from '@/stores/auth'

const { t } = useI18n()
const auth = useAuthStore()
const toasts = useToast()

const currentPassword = ref('')
const newPassword = ref('')
const confirmPassword = ref('')
const mismatch = ref(false)
const conflictError = ref('')
const fieldErrors = ref<Record<string, string>>({})
const pending = ref(false)

async function onSubmit(): Promise<void> {
  mismatch.value = false
  conflictError.value = ''
  fieldErrors.value = {}
  if (newPassword.value !== confirmPassword.value) {
    mismatch.value = true
    return
  }
  pending.value = true
  try {
    const session = await changeMyPassword({
      current_password: currentPassword.value,
      new_password: newPassword.value,
    })
    auth.applySession(session)
    currentPassword.value = ''
    newPassword.value = ''
    confirmPassword.value = ''
    toasts.success(t('app.settings.passwordChanged'))
  } catch (error) {
    fieldErrors.value = validationFields(error)
    if (error instanceof ApiError && error.isConflict) {
      conflictError.value = t('app.settings.passwordConflict')
      void auth.fetchMe()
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
  <form class="flex flex-col gap-4" data-password-form @submit.prevent="onSubmit">
    <h2 class="text-content text-base font-medium">{{ t('app.settings.password') }}</h2>
    <p v-if="conflictError" class="text-danger text-xs" role="alert">{{ conflictError }}</p>

    <div class="flex flex-col gap-1">
      <Label for="settings-current-password">{{ t('app.settings.currentPassword') }}</Label>
      <Input
        id="settings-current-password"
        v-model="currentPassword"
        type="password"
        autocomplete="current-password"
        :aria-invalid="Boolean(fieldErrors.current_password)"
        :aria-describedby="fieldErrors.current_password ? 'settings-current-password-error' : undefined"
      />
      <p v-if="fieldErrors.current_password" id="settings-current-password-error" class="text-danger text-xs" role="alert">{{ fieldErrors.current_password }}</p>
    </div>

    <div class="flex flex-col gap-1">
      <Label for="settings-new-password">{{ t('app.settings.newPassword') }}</Label>
      <Input
        id="settings-new-password"
        v-model="newPassword"
        type="password"
        autocomplete="new-password"
        :aria-invalid="Boolean(fieldErrors.new_password)"
        :aria-describedby="fieldErrors.new_password ? 'settings-new-password-error' : undefined"
      />
      <p v-if="fieldErrors.new_password" id="settings-new-password-error" class="text-danger text-xs" role="alert">{{ fieldErrors.new_password }}</p>
    </div>

    <div class="flex flex-col gap-1">
      <Label for="settings-confirm-password">{{ t('app.settings.confirmPassword') }}</Label>
      <Input
        id="settings-confirm-password"
        v-model="confirmPassword"
        type="password"
        autocomplete="new-password"
        :aria-invalid="mismatch"
        :aria-describedby="mismatch ? 'settings-confirm-password-error' : undefined"
      />
      <p v-if="mismatch" id="settings-confirm-password-error" class="text-danger text-xs" role="alert">{{ t('app.settings.passwordMismatch') }}</p>
    </div>

    <div>
      <Button type="submit" :disabled="pending">
        <Spinner v-if="pending" class="size-4" />
        {{ t('app.settings.changePassword') }}
      </Button>
    </div>
  </form>
</template>
