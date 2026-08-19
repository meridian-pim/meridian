import type { RouteRecordRaw } from 'vue-router'

/**
 * Widget 路由。独立布局与独立视图 —— 不是把用户侧 UI 缩小。
 *
 * 支持 query 定制：
 *   ?theme=dark|light|auto
 *   ?sections=events,tasks,dates
 *   ?days=7
 *   ?token=<只读访问令牌>
 */
export const widgetRoutes: RouteRecordRaw = {
  path: '/widget',
  component: () => import('@/layouts/WidgetLayout.vue'),
  meta: { public: true },
  children: [
    {
      path: '',
      name: 'widget-today',
      component: () => import('@/views/widget/TodayView.vue'),
      meta: { titleKey: 'app.nav.today' },
    },
  ],
}
