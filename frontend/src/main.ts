import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia } from 'pinia'
import { createApp } from 'vue'

import App from '@/App.vue'
import { setForbiddenHandler, setUnauthorizedHandler } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import { i18n } from '@/i18n'
import { queryClient } from '@/lib/query'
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
  void router.replace({ name: 'login', query: { redirect: current.fullPath } })
})

setForbiddenHandler(() => {
  const auth = useAuthStore()
  auth.markNotAdmin()
  queryClient.removeQueries({ queryKey: queryKeys.admin.all })
  if (router.currentRoute.value.name === 'forbidden') return
  void router.replace({ name: 'forbidden' })
})

app.mount('#app')
