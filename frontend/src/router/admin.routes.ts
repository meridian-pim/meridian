import type { RouteRecordRaw } from 'vue-router'

/** 管理侧路由。全部要求 is_admin，由根路由守卫检查。 */
export const adminRoutes: RouteRecordRaw = {
  path: '/admin',
  component: () => import('@/layouts/AdminLayout.vue'),
  meta: { requiresAuth: true, requiresAdmin: true },
  children: [
    {
      path: '',
      name: 'admin-system',
      component: () => import('@/views/admin/SystemView.vue'),
      meta: { titleKey: 'admin.nav.system' },
    },
    {
      path: 'settings',
      name: 'admin-settings',
      component: () => import('@/views/admin/SettingsView.vue'),
      meta: { titleKey: 'admin.nav.settings' },
    },
    {
      path: 'site-info',
      name: 'admin-site-info',
      component: () => import('@/views/admin/SiteInfoView.vue'),
      meta: { titleKey: 'admin.nav.siteInfo' },
    },
    {
      path: 'users',
      name: 'admin-users',
      component: () => import('@/views/admin/UsersView.vue'),
      meta: { titleKey: 'admin.nav.users' },
    },
    {
      path: 'dav',
      name: 'admin-dav',
      component: () => import('@/views/admin/DavView.vue'),
      meta: { titleKey: 'admin.nav.dav' },
    },
    {
      path: 'external-sync',
      name: 'admin-external-sync',
      component: () => import('@/views/admin/ExternalSyncView.vue'),
      meta: { titleKey: 'admin.nav.externalSync' },
    },
    {
      path: 'history',
      name: 'admin-history',
      component: () => import('@/views/admin/HistoryView.vue'),
      meta: { titleKey: 'admin.nav.history' },
    },
    {
      path: 'jobs',
      name: 'admin-jobs',
      component: () => import('@/views/admin/JobsView.vue'),
      meta: { titleKey: 'admin.nav.jobs' },
    },
    {
      path: 'logs',
      name: 'admin-logs',
      component: () => import('@/views/admin/LogsView.vue'),
      meta: { titleKey: 'admin.nav.logs' },
    },
    {
      path: 'plugins',
      name: 'admin-plugins',
      component: () => import('@/views/admin/PluginsView.vue'),
      meta: { titleKey: 'admin.nav.plugins' },
    },
    {
      path: 'plugins/:id',
      name: 'admin-plugin-settings',
      component: () => import('@/views/admin/PluginSettingsView.vue'),
      meta: { titleKey: 'admin.nav.plugins' },
    },
    {
      path: 'debug',
      name: 'admin-debug',
      component: () => import('@/views/admin/DebugView.vue'),
      meta: { titleKey: 'admin.nav.debug' },
    },
  ],
}
