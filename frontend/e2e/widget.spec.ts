import { expect, test, type Page } from '@playwright/test'

import {
  apiFetch,
  apiJson,
  createNonAdminUser,
  deleteAdminUser,
  deleteEventsMatching,
  deleteTasksMatching,
} from './helpers/api'
import { loginViaUi } from './helpers/auth'
import { unique } from './helpers/unique'

async function writableCalendarId(page: Page): Promise<number> {
  const data = await apiJson<{ items: Array<{ id: number; slug: string; writable: boolean }> }>(
    page,
    'GET',
    '/api/v1/calendars',
  )
  const row = data.items.find((item) => item.slug === 'calendar' && item.writable)
  if (!row) throw new Error('no writable calendar')
  return row.id
}

async function noHorizontalOverflow(page: Page): Promise<void> {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1,
  )
  expect(overflow).toBe(false)
}

const VIEWPORTS = [
  { name: '400x300', width: 400, height: 300 },
  { name: '500x400', width: 500, height: 400 },
  { name: '320x480', width: 320, height: 480 },
  { name: '1280x720', width: 1280, height: 720 },
  { name: '1920x1080', width: 1920, height: 1080 },
] as const

test('未登录看板不跳登录页', async ({ page }) => {
  await page.goto('/widget')
  await expect(page).toHaveURL(/\/widget/)
  await expect(page.getByTestId('widget-root')).toBeVisible()
  await expect(page.getByText('看板需要登录或令牌才能显示内容').first()).toBeVisible()
})

test('慢响应和首屏失败保留占位，重试成功后才按账号时区显示真实空态', async ({ page }) => {
  await loginViaUi(page)
  let release!: () => void
  const gate = new Promise<void>((resolve) => {
    release = resolve
  })
  let fail = true
  await page.route('**/widget/today*', async (route) => {
    await gate
    if (fail) {
      await route.fulfill({ status: 503, json: {} })
      return
    }
    await route.fulfill({
      json: {
        date: '2026-09-08',
        tzid: 'Asia/Shanghai',
        events: [],
        tasks: [],
        dates: [],
        current_event_ids: [],
        next_event_id: null,
        writable: false,
      },
    })
  })
  await page.clock.setFixedTime(new Date('2026-09-07T17:08:00Z'))
  await page.goto('/widget?chrome=0')
  const board = page.getByTestId('widget-board')
  await expect(board.getByRole('status')).toHaveText('加载中')
  await expect(board.getByTestId('widget-clock')).toHaveCount(0)
  await expect(board.getByTestId('widget-stream')).toHaveCount(0)
  release()
  await expect(board.getByRole('alert')).toBeVisible()
  await expect(board.getByTestId('widget-clock')).toHaveCount(0)
  fail = false
  await board.getByRole('button', { name: '重试' }).click()
  await expect(board.getByTestId('widget-clock')).toHaveText('01:08')
  await expect(board.getByText('今天没有待办')).toBeVisible()
})

test('同一看板刷新期间保留日程，撤权后收起上次内容', async ({ page }) => {
  await loginViaUi(page)
  let release!: () => void
  const gate = new Promise<void>((resolve) => {
    release = resolve
  })
  let mode = 'first'
  await page.route('**/widget/today*', async (route) => {
    if (mode === 'failed') return route.fulfill({ status: 503, json: {} })
    if (mode === 'revoked') return route.fulfill({ status: 401, json: {} })
    if (mode === 'refresh') await gate
    await route.fulfill({
      json: {
        date: '2026-09-08',
        tzid: 'Asia/Shanghai',
        events: [],
        dates: [],
        tasks: [
          { id: 71, summary: mode === 'first' ? '旧待办' : '新待办', tags: [], undated: true },
        ],
        current_event_ids: [],
        next_event_id: null,
        writable: false,
      },
    })
  })
  await page.goto('/widget')
  const refresh = async () => {
    await page.getByRole('button', { name: '看板选项' }).click()
    await page.getByRole('menuitem', { name: '刷新' }).click()
  }
  await expect(page.getByText('旧待办')).toBeVisible()
  mode = 'refresh'
  const pending = page.waitForRequest('**/widget/today*')
  await refresh()
  await pending
  await expect(page.getByText('旧待办')).toBeVisible()
  await expect(page.getByTestId('widget-clock')).toBeVisible()
  release()
  await expect(page.getByText('新待办')).toBeVisible()
  await expect(page.getByText('旧待办')).toHaveCount(0)
  mode = 'failed'
  await refresh()
  await expect(page.getByText('离线，显示上次内容')).toBeVisible()
  await expect(page.getByText('新待办')).toBeVisible()
  mode = 'revoked'
  await refresh()
  await expect(page.getByText('看板需要登录或令牌才能显示内容')).toBeVisible()
  await expect(page.getByText('新待办')).toHaveCount(0)
  await expect(page.getByTestId('widget-clock')).toHaveCount(0)
  mode = 'failed'
  await refresh()
  await expect(page.getByRole('alert')).toBeVisible()
  await expect(page.getByText('新待办')).toHaveCount(0)
})

for (const viewport of VIEWPORTS) {
  test(`登录后看板在 ${viewport.name} 可读且无横滚`, async ({ page }) => {
    await page.setViewportSize({ width: viewport.width, height: viewport.height })
    await loginViaUi(page)
    await page.goto('/widget')
    await expect(page.getByTestId('widget-board')).toBeVisible()
    await expect(page.getByTestId('widget-clock')).toBeVisible()
    await expect(page.getByText('重要日期')).toHaveCount(0)
    if (viewport.width >= 480) {
      await expect(page.getByText('今日日程')).toBeVisible()
      await expect(page.getByText('今日待办')).toBeVisible()
    }
    await noHorizontalOverflow(page)
  })
}

test('?theme=dark 只预览暗色，chrome=0 隐藏菜单', async ({ page }) => {
  await loginViaUi(page)
  await page.goto('/widget?theme=dark&chrome=0')
  await expect(page.getByTestId('widget-board')).toBeVisible()
  await expect(page.locator('html')).toHaveClass(/dark/)
  await expect(page.getByRole('button', { name: '看板选项' })).toHaveCount(0)
})

test('iframe 里能看见看板', async ({ page, baseURL }) => {
  await loginViaUi(page)
  await page.setContent(
    `<iframe title="board" src="${baseURL}/widget" width="640" height="400"></iframe>`,
  )
  const frame = page.frameLocator('iframe[title="board"]')
  await expect(frame.getByTestId('widget-board')).toBeVisible()
  await expect(frame.getByTestId('widget-clock')).toBeVisible()
})

test('二十条日程时区块内滚动、时钟仍在', async ({ page }) => {
  const prefix = unique('e2e-wdg')
  await loginViaUi(page)
  const calendarId = await writableCalendarId(page)
  const start = new Date()
  start.setHours(9, 0, 0, 0)
  try {
    for (let index = 0; index < 20; index += 1) {
      const from = new Date(start.getTime() + index * 30 * 60_000)
      const to = new Date(from.getTime() + 25 * 60_000)
      await apiJson(page, 'POST', '/api/v1/events', {
        data: {
          calendar_id: calendarId,
          summary: `${prefix} ${index + 1}`,
          dtstart: from.toISOString(),
          dtend: to.toISOString(),
          time_type: 'zoned',
          tzid: 'Asia/Shanghai',
        },
      })
    }
    await page.setViewportSize({ width: 400, height: 300 })
    await page.goto('/widget')
    await expect(page.getByTestId('widget-clock')).toBeVisible()
    const scroller = page.getByTestId('widget-stream')
    await expect(scroller.getByText(`${prefix} 1`, { exact: true })).toBeVisible()
    await expect
      .poll(async () => scroller.evaluate((node) => node.scrollHeight - node.clientHeight > 8))
      .toBe(true)
    await scroller.evaluate((node) => {
      node.scrollTop = node.scrollHeight
    })
    await expect(scroller.getByText(`${prefix} 20`, { exact: true })).toBeVisible()
    await expect(page.getByTestId('widget-clock')).toBeVisible()
  } finally {
    await deleteEventsMatching(page, prefix).catch(() => undefined)
  }
})

test('新用户空看板没有新建按钮', async ({ page, browser }) => {
  await loginViaUi(page)
  const username = unique('wdgempty')
  const created = await createNonAdminUser(page, username, 'password-ok')
  const guest = await browser.newContext()
  const guestPage = await guest.newPage()
  try {
    await loginViaUi(guestPage, username, 'password-ok')
    await guestPage.goto('/widget')
    await expect(guestPage.getByTestId('widget-board')).toBeVisible()
    const stream = guestPage.getByTestId('widget-stream')
    await expect(stream.getByText('今天没有安排', { exact: true })).toBeVisible()
    await expect(stream.getByText('今天没有待办', { exact: true })).toBeVisible()
    await expect(guestPage.getByText('接下来没有生日或纪念日')).toHaveCount(0)
    await expect(guestPage.getByText('重要日期')).toHaveCount(0)
    await expect(guestPage.getByRole('button', { name: '新建' })).toHaveCount(0)
  } finally {
    await guest.close()
    await deleteAdminUser(page, created.id).catch(() => undefined)
  }
})

test('#tag 在标题里是 chip；interactive=0 不能勾选', async ({ page }) => {
  const prefix = unique('e2e-chip')
  await loginViaUi(page)
  const calendarId = await writableCalendarId(page)
  try {
    await apiJson(page, 'POST', '/api/v1/events', {
      data: {
        calendar_id: calendarId,
        summary: `${prefix} standup #ops`,
        dtstart: new Date().toISOString(),
        dtend: new Date(Date.now() + 45 * 60_000).toISOString(),
        time_type: 'zoned',
        tzid: 'Asia/Shanghai',
      },
    })
    await apiJson(page, 'POST', '/api/v1/tasks', {
      data: {
        calendar_id: calendarId,
        summary: `${prefix} drill`,
        due: new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Shanghai' }),
        time_type: 'date',
        status: 'NEEDS-ACTION',
      },
    })
    await page.goto('/widget')
    await expect(page.getByText('#ops')).toBeVisible()
    await expect(page.getByRole('button', { name: `${prefix} drill` })).toBeVisible()

    await page.goto('/widget?interactive=0')
    await expect(page.getByText(`${prefix} drill`)).toBeVisible()
    await expect(page.getByRole('button', { name: `${prefix} drill` })).toHaveCount(0)
  } finally {
    await deleteEventsMatching(page, prefix).catch(() => undefined)
    await deleteTasksMatching(page, prefix).catch(() => undefined)
  }
})

test('hash token 无登录只读展示', async ({ page, browser }) => {
  await loginViaUi(page)
  const issued = await apiJson<{ id: number; token: string }>(
    page,
    'POST',
    '/api/v1/me/widget-tokens',
    {
      data: {
        label: unique('kiosk'),
        expires_at: new Date(Date.now() + 90 * 24 * 60 * 60 * 1000).toISOString(),
      },
    },
  )
  const kiosk = await browser.newContext()
  const kioskPage = await kiosk.newPage()
  try {
    await kioskPage.goto(`/widget?theme=dark&chrome=0#token=${encodeURIComponent(issued.token)}`)
    await expect(kioskPage).toHaveURL(/\/widget/)
    await expect(kioskPage.getByTestId('widget-board')).toBeVisible()
    await expect(kioskPage.getByTestId('widget-clock')).toBeVisible()
    await expect(kioskPage.locator('html')).toHaveClass(/dark/)
    await expect(kioskPage.getByRole('button', { name: '看板选项' })).toHaveCount(0)
    await expect(kioskPage.getByRole('button', { name: /drill|练习|Backup/ })).toHaveCount(0)
  } finally {
    await kiosk.close()
    await apiFetch(page, 'DELETE', `/api/v1/me/widget-tokens/${issued.id}`).catch(() => undefined)
  }
})

test('?sections=events 不渲染待办与日期列', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 720 })
  await loginViaUi(page)
  await page.goto('/widget?sections=events')
  await expect(page.getByTestId('widget-board')).toBeVisible()
  await expect(page.getByText('今日日程')).toBeVisible()
  await expect(page.getByText('今日待办')).toHaveCount(0)
  await expect(page.getByText('重要日期')).toHaveCount(0)
})

test('?sections=dates 能看到重要日期栏', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 720 })
  await loginViaUi(page)
  await page.goto('/widget?sections=dates')
  await expect(page.getByTestId('widget-board')).toBeVisible()
  await expect(page.getByText('重要日期')).toBeVisible()
})
