import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'

import { adminRoutes } from '@/router/admin.routes'
import { appRoutes } from '@/router/app.routes'
import { widgetRoutes } from '@/router/widget.routes'

const routes: RouteRecordRaw[] = [
  { path: '/', redirect: '/app' },
  appRoutes,
  adminRoutes,
  widgetRoutes,
  {
    path: '/:pathMatch(.*)*',
    name: 'not-found',
    component: () => import('@/views/NotFoundView.vue'),
  },
]

export const router = createRouter({
  history: createWebHistory(),
  routes,
  scrollBehavior: (_to, _from, saved) => saved ?? { top: 0 },
})
