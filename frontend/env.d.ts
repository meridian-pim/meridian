/// <reference types="vite/client" />

export {}

declare module 'vue-router' {
  interface RouteMeta {
    /** 不要求登录（/login、/forbidden、/widget） */
    public?: boolean
    /** /app 与 /admin 默认需要登录 */
    requiresAuth?: boolean
    /** /admin 需要 is_admin；非管理员进 ForbiddenView，不循环跳转 */
    requiresAdmin?: boolean
    /** vue-i18n key，如 app.nav.today */
    titleKey?: string
  }
}
