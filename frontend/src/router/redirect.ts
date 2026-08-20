/** 登录后回跳：只允许站内路径，挡住 `//evil` 一类开重定向。 */
export function safeRedirectPath(raw: unknown, fallback = '/app'): string {
  if (typeof raw !== 'string') return fallback
  if (!raw.startsWith('/')) return fallback
  if (raw.startsWith('//')) return fallback
  if (raw.startsWith('/login')) return fallback
  if (raw.startsWith('/setup')) return fallback
  return raw
}
