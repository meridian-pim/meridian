<script setup lang="ts">
import { computed, reactive, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import type { AdminUserCreateIn, AdminUserOut, AdminUserPatchIn } from '@/api/admin'
import {
  userGuards,
  type UserGuardContext,
  type UserGuardReason,
} from '@/components/admin/selfUser'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/components/ui/tooltip'
import TimezonePicker from '@/components/form/TimezonePicker.vue'

const MIN_PASSWORD_LENGTH = 8

const props = defineProps<{
  user: AdminUserOut | null
  guardContext: UserGuardContext
  saving?: boolean
}>()

const emit = defineEmits<{
  create: [body: AdminUserCreateIn]
  patch: [body: AdminUserPatchIn]
}>()

const open = defineModel<boolean>('open', { default: false })
const { t } = useI18n()

const isCreate = computed(() => props.user == null)
const guards = computed(() =>
  props.user
    ? userGuards(props.user, props.guardContext)
    : { demote: null, disable: null, delete: null },
)

const form = reactive({
  username: '',
  password: '',
  display_name: '',
  email: '',
  default_tzid: 'UTC',
  week_start: '1',
  is_admin: false,
  is_active: true,
})

const fieldError = reactive<Record<string, string>>({})

watch(
  () => [open.value, props.user] as const,
  ([isOpen, user]) => {
    if (!isOpen) return
    fieldError.username = ''
    fieldError.password = ''
    if (user) {
      form.username = user.username
      form.password = ''
      form.display_name = user.display_name
      form.email = user.email ?? ''
      form.is_admin = user.is_admin
      form.is_active = user.is_active
      return
    }
    form.username = ''
    form.password = ''
    form.display_name = ''
    form.email = ''
    form.default_tzid = 'UTC'
    form.week_start = '1'
    form.is_admin = false
    form.is_active = true
  },
)

function guardText(reason: UserGuardReason | null): string {
  if (!reason) return ''
  return t(`admin.users.guard.${reason}`)
}

function onAdmin(value: boolean | 'indeterminate'): void {
  if (guards.value.demote) return
  form.is_admin = value === true
}

function onActive(value: boolean | 'indeterminate'): void {
  if (guards.value.disable) return
  form.is_active = value === true
}

function onSubmit(): void {
  fieldError.username = ''
  fieldError.password = ''
  if (isCreate.value && form.username.trim() === '') {
    fieldError.username = t('admin.users.usernameRequired')
    return
  }
  if (isCreate.value && form.password.length < MIN_PASSWORD_LENGTH) {
    fieldError.password = t('admin.users.passwordTooShort')
    return
  }
  if (isCreate.value) {
    emit('create', {
      username: form.username.trim(),
      password: form.password,
      display_name: form.display_name.trim() || null,
      email: form.email.trim() || null,
      default_tzid: form.default_tzid || null,
      week_start: Number(form.week_start),
      is_admin: form.is_admin,
    })
    return
  }
  const current = props.user
  if (!current) return
  const body: AdminUserPatchIn = {}
  if (form.display_name.trim() && form.display_name.trim() !== current.display_name) {
    body.display_name = form.display_name.trim()
  }
  const email = form.email.trim() || null
  if (email !== current.email) body.email = email
  if (form.is_admin !== current.is_admin && !guards.value.demote) body.is_admin = form.is_admin
  if (form.is_active !== current.is_active && !guards.value.disable) body.is_active = form.is_active
  emit('patch', body)
}
</script>

<template>
  <TooltipProvider>
    <Dialog v-model:open="open">
      <DialogContent class="z-overlay sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>
            {{
              isCreate
                ? t('admin.users.createTitle')
                : t('admin.users.editTitle', { name: user?.display_name || user?.username || '' })
            }}
          </DialogTitle>
          <DialogDescription class="sr-only">{{ t('admin.users.title') }}</DialogDescription>
        </DialogHeader>
        <form class="flex flex-col gap-3" @submit.prevent="onSubmit">
          <div v-if="isCreate" class="flex flex-col gap-1">
            <Label for="admin-user-username">{{ t('admin.common.username') }}</Label>
            <Input
              id="admin-user-username"
              v-model="form.username"
              :aria-invalid="Boolean(fieldError.username)"
            />
            <p v-if="fieldError.username" class="text-danger text-xs">{{ fieldError.username }}</p>
          </div>
          <div v-if="isCreate" class="flex flex-col gap-1">
            <Label for="admin-user-password">{{ t('admin.users.password') }}</Label>
            <Input
              id="admin-user-password"
              v-model="form.password"
              type="password"
              autocomplete="new-password"
              :aria-invalid="Boolean(fieldError.password)"
            />
            <p v-if="fieldError.password" class="text-danger text-xs">{{ fieldError.password }}</p>
          </div>
          <div class="flex flex-col gap-1">
            <Label for="admin-user-display">{{ t('admin.users.displayName') }}</Label>
            <Input id="admin-user-display" v-model="form.display_name" />
          </div>
          <div class="flex flex-col gap-1">
            <Label for="admin-user-email">{{ t('admin.users.email') }}</Label>
            <Input id="admin-user-email" v-model="form.email" type="email" />
          </div>
          <TimezonePicker v-if="isCreate" v-model="form.default_tzid" />
          <div v-if="isCreate" class="flex flex-col gap-1">
            <Label>{{ t('admin.users.weekStart') }}</Label>
            <Select
              :model-value="form.week_start"
              @update:model-value="form.week_start = String($event ?? '1')"
            >
              <SelectTrigger class="w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem
                  v-for="day in ['1', '2', '3', '4', '5', '6', '7']"
                  :key="day"
                  :value="day"
                >
                  {{ t(`admin.users.weekStartDay.${day}`) }}
                </SelectItem>
              </SelectContent>
            </Select>
          </div>
          <Tooltip :disabled="!guards.demote">
            <TooltipTrigger as-child>
              <label
                class="inline-flex items-center gap-2 text-sm"
                :title="guardText(guards.demote)"
              >
                <Checkbox
                  :model-value="form.is_admin"
                  :disabled="Boolean(guards.demote)"
                  data-testid="user-is-admin"
                  @update:model-value="onAdmin"
                />
                {{ t('admin.users.isAdmin') }}
              </label>
            </TooltipTrigger>
            <TooltipContent v-if="guards.demote">{{ guardText(guards.demote) }}</TooltipContent>
          </Tooltip>
          <Tooltip v-if="!isCreate" :disabled="!guards.disable">
            <TooltipTrigger as-child>
              <label
                class="inline-flex items-center gap-2 text-sm"
                :title="guardText(guards.disable)"
              >
                <Checkbox
                  :model-value="form.is_active"
                  :disabled="Boolean(guards.disable)"
                  data-testid="user-is-active"
                  @update:model-value="onActive"
                />
                {{ t('admin.users.isActive') }}
              </label>
            </TooltipTrigger>
            <TooltipContent v-if="guards.disable">{{ guardText(guards.disable) }}</TooltipContent>
          </Tooltip>
          <DialogFooter>
            <Button type="button" variant="outline" @click="open = false">{{
              t('common.action.cancel')
            }}</Button>
            <Button type="submit" :disabled="saving">
              {{ saving ? t('admin.common.saving') : t('common.action.save') }}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  </TooltipProvider>
</template>
