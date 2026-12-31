import type { RouteRecordRaw } from 'vue-router'

/**
 * 用户侧路由。日历的视图类型与日期走 query string（?view=week&date=2026-08-17），
 * 这样链接可分享、刷新后状态保持。
 */
export const appRoutes: RouteRecordRaw = {
  path: '/app',
  component: () => import('@/layouts/AppLayout.vue'),
  meta: { requiresAuth: true },
  children: [
    {
      path: '',
      name: 'app-overview',
      component: () => import('@/views/app/OverviewView.vue'),
      meta: { titleKey: 'app.nav.today' },
    },
    {
      path: 'calendar',
      name: 'app-calendar',
      component: () => import('@/views/app/CalendarView.vue'),
      meta: { titleKey: 'app.nav.calendar' },
    },
    {
      path: 'tasks',
      name: 'app-tasks',
      component: () => import('@/views/app/TasksView.vue'),
      meta: { titleKey: 'app.nav.tasks' },
    },
    {
      path: 'extensions/:plugin([a-z][a-z0-9_]*)/projects/:project([1-9][0-9]*)?',
      name: 'app-project-page',
      component: () => import('@/views/app/PluginProjectView.vue'),
      meta: { titleKey: 'app.projectPage.title' },
    },
    {
      path: 'time',
      name: 'app-time',
      component: () => import('@/views/app/TimeView.vue'),
      meta: { titleKey: 'app.nav.time' },
    },
    {
      path: 'contacts/:id?',
      name: 'app-contacts',
      component: () => import('@/views/app/ContactsView.vue'),
      meta: { titleKey: 'app.nav.contacts' },
    },
    {
      path: 'search',
      name: 'app-search',
      component: () => import('@/views/app/SearchView.vue'),
      meta: { titleKey: 'app.nav.search' },
    },
    {
      path: 'trash',
      name: 'app-trash',
      component: () => import('@/views/app/TrashView.vue'),
      meta: { titleKey: 'app.nav.trash' },
    },
    {
      path: 'settings',
      name: 'app-settings',
      redirect: { name: 'app-settings-appearance' },
    },
    ...(
      [
        'appearance',
        'today',
        'account',
        'security',
        'reminders',
        'highlights',
        'sync',
        'external-sync',
        'data',
      ] as const
    ).map((section) => ({
      path: `settings/${section}`,
      name: `app-settings-${section}`,
      component: () => import('@/views/app/SettingsView.vue'),
      meta: { titleKey: 'app.nav.settings', settingsSection: section },
    })),
    {
      path: 'settings/plugins',
      name: 'app-plugin-settings',
      component: () => import('@/views/app/PluginsView.vue'),
      meta: { titleKey: 'app.settings.plugins.title', settingsSection: 'plugins' },
    },
    {
      path: 'settings/plugins/:id',
      name: 'app-plugin-settings-detail',
      component: () => import('@/views/app/PluginSettingsView.vue'),
      meta: { titleKey: 'app.settings.plugins.title' },
    },
    {
      path: 'tags',
      name: 'app-tags',
      component: () => import('@/views/app/TagsView.vue'),
      meta: { titleKey: 'app.nav.tags' },
    },
    {
      path: 'calendars',
      name: 'app-calendars',
      component: () => import('@/views/app/CalendarsView.vue'),
      meta: { titleKey: 'app.nav.calendars' },
    },
    {
      path: 'addressbooks',
      name: 'app-addressbooks',
      component: () => import('@/views/app/AddressbooksView.vue'),
      meta: { titleKey: 'app.nav.addressbooks' },
    },
  ],
}
