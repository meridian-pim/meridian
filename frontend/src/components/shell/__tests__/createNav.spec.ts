import { describe, expect, it } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import {
  goNewItem,
  goNewTimer,
  isCreatePageRoute,
  newItemTarget,
  omitNewQuery,
} from '@/components/shell/createNav'

describe('newItemTarget', () => {
  it('已在目标页则合并 query 并 replace，只加 new', () => {
    expect(
      newItemTarget('event', {
        name: 'app-calendar',
        query: { view: 'month', date: '2026-09-15' },
      }),
    ).toEqual({
      name: 'app-calendar',
      query: { view: 'month', date: '2026-09-15', new: '1' },
      replace: true,
    })

    expect(
      newItemTarget('task', {
        name: 'app-tasks',
        query: { view: 'upcoming', tag: 'study' },
      }),
    ).toEqual({
      name: 'app-tasks',
      query: { view: 'upcoming', tag: 'study', new: '1' },
      replace: true,
    })
  })

  it('跨页只带 new，不把搜索 q 或日历 view 带到目标页', () => {
    expect(
      newItemTarget('event', {
        name: 'app-search',
        query: { q: 'hello', view: 'month' },
      }),
    ).toEqual({
      name: 'app-calendar',
      query: { new: '1' },
      replace: false,
    })

    expect(
      newItemTarget('task', {
        name: 'app-calendar',
        query: { view: 'month', date: '2026-09-15' },
      }),
    ).toEqual({
      name: 'app-tasks',
      query: { new: '1' },
      replace: false,
    })
  })
})

describe('omitNewQuery', () => {
  it('只删 new，保留其余键', () => {
    expect(omitNewQuery({ view: 'upcoming', tag: 'study', new: '1' })).toEqual({
      view: 'upcoming',
      tag: 'study',
    })
    expect(omitNewQuery({ view: 'month' })).toEqual({ view: 'month' })
  })
})

describe('isCreatePageRoute', () => {
  it('日历 / 待办 / 联系人 / 工时由页面自己处理 c', () => {
    expect(isCreatePageRoute('app-calendar')).toBe(true)
    expect(isCreatePageRoute('app-tasks')).toBe(true)
    expect(isCreatePageRoute('app-contacts')).toBe(true)
    expect(isCreatePageRoute('app-time')).toBe(true)
    expect(isCreatePageRoute('app-overview')).toBe(false)
    expect(isCreatePageRoute('app-search')).toBe(false)
  })
})

describe('goNewItem', () => {
  it('已在日历页 replace 合并 query', async () => {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/calendar', name: 'app-calendar', component: { template: '<div />' } }],
    })
    await router.push({ name: 'app-calendar', query: { view: 'month', date: '2026-09-15' } })
    await router.isReady()
    await goNewItem(router, router.currentRoute.value, 'event')
    expect(router.currentRoute.value.name).toBe('app-calendar')
    expect(router.currentRoute.value.query).toEqual({
      view: 'month',
      date: '2026-09-15',
      new: '1',
    })
  })
})

describe('goNewTimer', () => {
  it('已在工时页 merge query 并 replace', async () => {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/time', name: 'app-time', component: { template: '<div />' } }],
    })
    await router.push({ name: 'app-time', query: { date: '2026-08-23', tab: 'report' } })
    await router.isReady()
    await goNewTimer(router, router.currentRoute.value)
    expect(router.currentRoute.value.name).toBe('app-time')
    expect(router.currentRoute.value.query).toEqual({
      date: '2026-08-23',
      tab: 'report',
      new: '1',
    })
  })

  it('跨页只带 new，不把搜索 q 或日历 view 带到工时页', async () => {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/search', name: 'app-search', component: { template: '<div />' } },
        { path: '/time', name: 'app-time', component: { template: '<div />' } },
      ],
    })
    await router.push({ name: 'app-search', query: { q: 'hello', view: 'month' } })
    await router.isReady()
    await goNewTimer(router, router.currentRoute.value)
    expect(router.currentRoute.value.name).toBe('app-time')
    expect(router.currentRoute.value.query).toEqual({ new: '1' })
  })
})
