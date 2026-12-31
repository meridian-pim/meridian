import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia } from 'pinia'
import { createApp, nextTick } from 'vue'

import App from '@/App.vue'
import { setForbiddenHandler, setUnauthorizedHandler } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import { i18n } from '@/i18n'
import { queryClient } from '@/lib/query'
import { ACTIVE_USER_KEY } from '@/lib/offlineStore'
import { bindSessionRevision, SESSION_CHANGED_KEY, sessionRevision } from '@/lib/sessionGuard'
import { offlineState } from '@/lib/offlineState'
import { router } from '@/router'
import { useAuthStore } from '@/stores/auth'
import '@/styles/main.css'

const app = createApp(App)
const pinia = createPinia()

app.use(pinia)
app.use(i18n)
app.use(router)
app.use(VueQueryPlugin, { queryClient })

document.documentElement.lang = i18n.global.locale.value

setUnauthorizedHandler(() => {
  const auth = useAuthStore()
  auth.clear()
  const current = router.currentRoute.value
  const name = typeof current.name === 'string' ? current.name : ''
  if (
    current.path === '/widget' ||
    current.path.startsWith('/widget/') ||
    name.startsWith('widget-')
  ) {
    return
  }
  if (current.name === 'login') return
  void nextTick(() => router.replace({ name: 'login' }))
})

setForbiddenHandler(() => {
  const auth = useAuthStore()
  auth.markNotAdmin()
  queryClient.removeQueries({ queryKey: queryKeys.admin.all })
  if (router.currentRoute.value.name === 'forbidden') return
  void nextTick(() => router.replace({ name: 'forbidden' }))
})

window.addEventListener('storage', (event) => {
  const auth = useAuthStore()
  if (!auth.user) return
  if (
    event.key === ACTIVE_USER_KEY &&
    event.oldValue === String(auth.user.id) &&
    event.oldValue !== event.newValue
  ) {
    if (auth.offlineSession) {
      auth.clear()
      void router.replace({ name: 'login' })
      return
    }
    offlineState.snapshot = null
    offlineState.preferCache = false
    offlineState.displayingStale = false
    return
  }
  if (event.key !== SESSION_CHANGED_KEY || !event.newValue || event.newValue !== sessionRevision())
    return
  let changed = false
  try {
    const message = JSON.parse(event.newValue) as { userId?: unknown }
    changed =
      message.userId === null ||
      (typeof message.userId === 'number' && message.userId !== auth.user.id)
  } catch {
    return
  }
  if (!changed) {
    bindSessionRevision(auth.user.id)
    return
  }
  auth.clear()
  const current = router.currentRoute.value
  if (current.path.startsWith('/app') || current.path.startsWith('/admin')) {
    void nextTick(() => router.replace({ name: 'login' }))
  }
})

app.mount('#app')
