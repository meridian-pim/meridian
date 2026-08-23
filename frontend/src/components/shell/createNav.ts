import type { LocationQuery, RouteLocationNormalizedLoaded, Router } from 'vue-router'

export type CreateKind = 'event' | 'task' | 'contact'

export const CREATE_ROUTE_BY_KIND = {
  event: 'app-calendar',
  task: 'app-tasks',
  contact: 'app-contacts',
} as const

export type CreateRouteName = (typeof CREATE_ROUTE_BY_KIND)[CreateKind]

/** 这些页的 `c` 由页面自己建当前类型，外壳不要再开新建菜单。 */
export function isCreatePageRoute(name: RouteLocationNormalizedLoaded['name']): boolean {
  return (
    name === 'app-calendar' ||
    name === 'app-tasks' ||
    name === 'app-contacts' ||
    name === 'app-time'
  )
}

/**
 * 已在目标页则合并当前 query 并 replace，只加 `new=1`。
 * 跨页只带 `{ new: '1' }`，不要把搜索的 `q`、日历的 view 带到另一页。
 */
export function newItemTarget(
  kind: CreateKind,
  current: Pick<RouteLocationNormalizedLoaded, 'name' | 'query'>,
): { name: CreateRouteName; query: LocationQuery; replace: boolean } {
  const name = CREATE_ROUTE_BY_KIND[kind]
  if (current.name === name) {
    return { name, query: { ...current.query, new: '1' }, replace: true }
  }
  return { name, query: { new: '1' }, replace: false }
}

export function goNewItem(
  router: Router,
  current: Pick<RouteLocationNormalizedLoaded, 'name' | 'query'>,
  kind: CreateKind,
): ReturnType<Router['push']> {
  const target = newItemTarget(kind, current)
  const to = { name: target.name, query: target.query }
  return target.replace ? router.replace(to) : router.push(to)
}

export function goNewTimer(
  router: Router,
  current: Pick<RouteLocationNormalizedLoaded, 'name' | 'query'>,
): ReturnType<Router['push']> {
  if (current.name === 'app-time') {
    return router.replace({ name: 'app-time', query: { ...current.query, new: '1' } })
  }
  return router.push({ name: 'app-time', query: { new: '1' } })
}

/** 消费 `new` 之后只删这一键，保留 view / date / tag。 */
export function omitNewQuery(query: LocationQuery): LocationQuery {
  if (query.new == null) return query
  const next = { ...query }
  delete next.new
  return next
}
