<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import { ApiError, isNetworkError } from '@/api/client'
import { showNetworkErrorToast } from '@/composables/useToast'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Spinner } from '@/components/ui/spinner'
import { safeRedirectPath } from '@/router/redirect'
import { useAuthStore } from '@/stores/auth'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const username = ref('')
const password = ref('')
const submitting = ref(false)
const errorMessage = ref<string | null>(null)

const errorId = 'login-error'

function messageFromError(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 429 || error.code === 'rate_limited') {
      return t('auth.login.rateLimited')
    }
    return error.message
  }
  return t('common.error.generic')
}

async function onSubmit(): Promise<void> {
  if (submitting.value) return
  submitting.value = true
  errorMessage.value = null
  try {
    await auth.login(username.value, password.value)
    await router.replace(safeRedirectPath(route.query.redirect))
  } catch (error) {
    errorMessage.value = messageFromError(error)
    if (isNetworkError(error)) showNetworkErrorToast(error.message)
  } finally {
    submitting.value = false
  }
}

const usernameInvalid = computed(() => errorMessage.value !== null)
</script>

<template>
  <div class="bg-surface flex h-dvh overflow-y-auto p-8">
    <Card class="m-auto w-full max-w-sm shadow-raised">
      <CardHeader>
        <CardTitle class="text-xl font-semibold">{{ t('auth.login.title') }}</CardTitle>
        <CardDescription>{{ t('auth.login.description') }}</CardDescription>
      </CardHeader>
      <CardContent>
        <form class="space-y-6" @submit.prevent="onSubmit">
          <p
            v-if="errorMessage"
            :id="errorId"
            class="text-danger text-xs"
            role="alert"
          >
            {{ errorMessage }}
          </p>

          <div class="space-y-3">
            <div class="space-y-2">
              <Label for="login-username">{{ t('auth.login.username') }}</Label>
              <Input
                id="login-username"
                v-model="username"
                name="username"
                type="text"
                autocomplete="username"
                autocapitalize="none"
                spellcheck="false"
                autofocus
                :aria-invalid="usernameInvalid"
                :aria-describedby="errorMessage ? errorId : undefined"
              />
            </div>
            <div class="space-y-2">
              <Label for="login-password">{{ t('auth.login.password') }}</Label>
              <Input
                id="login-password"
                v-model="password"
                name="password"
                type="password"
                autocomplete="current-password"
                :aria-invalid="usernameInvalid"
                :aria-describedby="errorMessage ? errorId : undefined"
              />
            </div>
          </div>

          <Button type="submit" class="w-full" :disabled="submitting" :aria-busy="submitting">
            <Spinner v-if="submitting" />
            {{ t('auth.login.submit') }}
          </Button>
        </form>
      </CardContent>
    </Card>
  </div>
</template>
