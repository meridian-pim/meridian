import type { RouteRecordRaw } from 'vue-router'

/** 管理侧路由。全部要求 is_admin，由 AdminLayout 的守卫检查。 */
export const adminRoutes: RouteRecordRaw = {
  path: '/admin',
  component: () => import('@/layouts/AdminLayout.vue'),
  meta: { requiresAdmin: true },
  children: [
    {
      path: '',
      name: 'admin-system',
      component: () => import('@/views/admin/SystemView.vue'),
      meta: { title: '系统状态' },
    },
    {
      path: 'users',
      name: 'admin-users',
      component: () => import('@/views/admin/UsersView.vue'),
      meta: { title: '用户与凭证' },
    },
    {
      path: 'dav',
      name: 'admin-dav',
      component: () => import('@/views/admin/DavView.vue'),
      meta: { title: 'DAV 集合' },
    },
    {
      path: 'external-sync',
      name: 'admin-external-sync',
      component: () => import('@/views/admin/ExternalSyncView.vue'),
      meta: { title: '外部同步' },
    },
    {
      path: 'history',
      name: 'admin-history',
      component: () => import('@/views/admin/HistoryView.vue'),
      meta: { title: '全局历史' },
    },
    {
      path: 'jobs',
      name: 'admin-jobs',
      component: () => import('@/views/admin/JobsView.vue'),
      meta: { title: '后台任务' },
    },
    {
      path: 'debug',
      name: 'admin-debug',
      component: () => import('@/views/admin/DebugView.vue'),
      meta: { title: 'DAV 调试' },
    },
  ],
}
