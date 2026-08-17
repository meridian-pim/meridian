import type { RouteRecordRaw } from 'vue-router'

/**
 * 用户侧路由。日历的视图类型与日期走 query string（?view=week&date=2026-08-17），
 * 这样链接可分享、刷新后状态保持。
 */
export const appRoutes: RouteRecordRaw = {
  path: '/app',
  component: () => import('@/layouts/AppLayout.vue'),
  children: [
    {
      path: '',
      name: 'app-overview',
      component: () => import('@/views/app/OverviewView.vue'),
      meta: { title: '今日' },
    },
    {
      path: 'calendar',
      name: 'app-calendar',
      component: () => import('@/views/app/CalendarView.vue'),
      meta: { title: '日历' },
    },
    {
      path: 'tasks',
      name: 'app-tasks',
      component: () => import('@/views/app/TasksView.vue'),
      meta: { title: '待办' },
    },
    {
      path: 'contacts/:id?',
      name: 'app-contacts',
      component: () => import('@/views/app/ContactsView.vue'),
      meta: { title: '联系人' },
    },
    {
      path: 'search',
      name: 'app-search',
      component: () => import('@/views/app/SearchView.vue'),
      meta: { title: '搜索' },
    },
    {
      path: 'trash',
      name: 'app-trash',
      component: () => import('@/views/app/TrashView.vue'),
      meta: { title: '回收站' },
    },
    {
      path: 'settings',
      name: 'app-settings',
      component: () => import('@/views/app/SettingsView.vue'),
      meta: { title: '设置' },
    },
  ],
}
