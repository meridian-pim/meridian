<script setup lang="ts">
import { computed, onBeforeMount, onUnmounted, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { toast } from 'vue-sonner'

import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import DevWatermark from '@/components/common/DevWatermark.vue'
import { Toaster } from '@/components/ui/sonner'
import { resolveConfirm, resolveUnsaved } from '@/composables/useConfirm'
import { resolveLocalePreference } from '@/i18n'
import { startupFailure } from '@/lib/offlineAccess'
import { Button } from '@/components/ui/button'
import { useAuthStore } from '@/stores/auth'
import { useUiStore } from '@/stores/ui'

const { t, locale } = useI18n()
const auth = useAuthStore()
function retry() {
  window.location.reload()
}
const ui = useUiStore()

watch(
  () => auth.user?.locale_preference ?? 'auto',
  (preference) => {
    const resolved = resolveLocalePreference(preference)
    locale.value = resolved
    document.documentElement.lang = resolved
  },
  { immediate: true },
)

watch(
  () => auth.user?.id,
  (_, previous) => {
    if (previous == null) return
    resolveConfirm(false)
    resolveUnsaved('cancel')
    toast.dismiss()
  },
)

onBeforeMount(() => ui.startThemeSync())
onUnmounted(() => ui.stopThemeSync())

const toasterTheme = computed(() => {
  if (ui.theme === 'light' || ui.theme === 'dark') return ui.theme
  return 'system'
})
</script>

<template>
  <Toaster
    class="z-toast duration-base"
    :theme="toasterTheme"
    position="bottom-right"
    :duration="5000"
    :container-aria-label="t('common.toast.container')"
    :mobile-offset="{
      bottom:
        'calc(var(--mobile-tabbar-height) + var(--safe-bottom) + var(--fab-clearance) + 0.75rem)',
    }"
    :style="{ zIndex: 'var(--z-toast)' }"
    :toast-options="{
      classes: { toast: 'duration-base' },
      closeButtonAriaLabel: t('common.action.close'),
    }"
  />
  <ConfirmDialog />
  <DevWatermark />
  <!-- 失去身份时立即卸载受保护的页面，避免草稿守卫阻止退出后仍显示原账号内容。 -->
  <main
    v-if="startupFailure && !auth.isAuthenticated"
    class="mx-auto mt-20 max-w-md space-y-4 px-5"
    role="alert"
  >
    <h1 class="font-medium">{{ t('app.settings.section.sync.title') }}</h1>
    <p>{{ t('app.shell.sync.' + startupFailure) }}</p>
    <Button @click="retry">{{ t('common.action.retry') }}</Button>
  </main>
  <RouterView
    v-else-if="
      (!$route.meta.requiresAuth || auth.isAuthenticated) &&
      (!$route.meta.requiresAdmin || auth.isAdmin)
    "
    :key="$route.meta.requiresAuth ? auth.user?.id : undefined"
  />
</template>
