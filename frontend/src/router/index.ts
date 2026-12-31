import {
  createRouter,
  createWebHistory,
  type RouteLocationNormalized,
  type RouteRecordRaw,
} from 'vue-router'

import { queryKeys } from '@/api/queryKeys'
import { startupFailure } from '@/lib/offlineAccess'
import { queryClient } from '@/lib/query'
import { getNeedsSetup } from '@/api/setup'
import { adminRoutes } from '@/router/admin.routes'
import { appRoutes } from '@/router/app.routes'
import { safeRedirectPath } from '@/router/redirect'
import { widgetRoutes } from '@/router/widget.routes'
import { useAuthStore } from '@/stores/auth'

export { safeRedirectPath } from '@/router/redirect'

const routes: RouteRecordRaw[] = [
  { path: '/', redirect: '/app' },
  {
    path: '/login',
    name: 'login',
    component: () => import('@/views/LoginView.vue'),
    meta: { public: true, titleKey: 'auth.login.title' },
  },
  {
    path: '/setup',
    name: 'setup',
    component: () => import('@/views/SetupView.vue'),
    meta: { public: true, titleKey: 'auth.setup.title' },
  },
  {
    path: '/forbidden',
    name: 'forbidden',
    component: () => import('@/views/ForbiddenView.vue'),
    meta: { public: true, titleKey: 'admin.forbidden.title' },
  },
  appRoutes,
  adminRoutes,
  widgetRoutes,
  {
    path: '/:pathMatch(.*)*',
    name: 'not-found',
    component: () => import('@/views/NotFoundView.vue'),
    meta: { titleKey: 'common.error.notFound' },
  },
]

export const router = createRouter({
  history: createWebHistory(),
  routes,
  scrollBehavior(_to, _from, saved) {
    const main = typeof document !== 'undefined' ? document.getElementById('main-content') : null
    if (main && !saved) main.scrollTop = 0
    return saved ?? { top: 0 }
  },
})

function isPublic(to: RouteLocationNormalized): boolean {
  return to.matched.some((record) => record.meta.public === true)
}

function needsAuth(to: RouteLocationNormalized): boolean {
  return to.matched.some(
    (record) => record.meta.requiresAuth === true || record.meta.requiresAdmin === true,
  )
}

function needsAdmin(to: RouteLocationNormalized): boolean {
  return to.matched.some((record) => record.meta.requiresAdmin === true)
}

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  startupFailure.value = null
  if (
    (to.matched.some((record) => record.name === 'app-overview' || record.path === '/app') ||
      to.name === 'login') &&
    (await auth.restoreLocal())
  ) {
    return to.name === 'login' ? safeRedirectPath(to.query.redirect) : true
  }
  let needsSetup: boolean
  try {
    needsSetup = await getNeedsSetup()
  } catch {
    startupFailure.value ??= 'missing'
    return false
  }
  if (needsSetup) {
    if (to.name === 'setup') return true
    return { name: 'setup' }
  }
  if (to.name === 'setup') {
    return { name: 'login' }
  }

  if (isPublic(to) && to.name !== 'login') {
    return true
  }

  await auth.hydrate()
  if (startupFailure.value && !auth.isAuthenticated) return to.name === 'login'
  startupFailure.value = null

  if (to.name === 'login') {
    if (auth.isAuthenticated) return safeRedirectPath(to.query.redirect)
    return true
  }

  if (!needsAuth(to)) return true

  if (!auth.isAuthenticated) {
    if (to.name === 'login') return true
    return { name: 'login', query: { redirect: to.fullPath } }
  }

  if (needsAdmin(to)) {
    // hydrate 只跑一次；进 /admin 必须再问一次 /auth/me，否则被降权后
    // Pinia 仍是 is_admin，vue-query 还会把 30s 内的管理数据当新鲜的读。
    try {
      await auth.fetchMe()
    } catch {
      queryClient.removeQueries({ queryKey: queryKeys.admin.all })
      return { name: 'forbidden' }
    }
    if (!auth.isAdmin) {
      queryClient.removeQueries({ queryKey: queryKeys.admin.all })
      return { name: 'forbidden' }
    }
  }

  return true
})
