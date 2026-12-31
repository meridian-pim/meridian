import { expect, test } from '@playwright/test'

import { apiFetch, createNonAdminUser, deleteAdminUser, disableAdminUser } from './helpers/api'
import { loginViaUi, logoutViaUi } from './helpers/auth'
import { unique } from './helpers/unique'

test('非管理员访问 /admin 被拒绝', async ({ page, browser }) => {
  const username = unique('e2eg').replaceAll('-', '').slice(0, 32)
  const password = 'e2e-guest-pass'
  await loginViaUi(page)
  const created = await createNonAdminUser(page, username, password)
  const guest = await browser.newContext({
    locale: 'zh-CN',
    timezoneId: 'Asia/Shanghai',
    baseURL: process.env.E2E_BASE_URL ?? 'http://localhost:5173',
  })
  const guestPage = await guest.newPage()
  try {
    await loginViaUi(guestPage, username, password)
    const adminRequests: string[] = []
    guestPage.on('request', (request) => {
      if (request.url().includes('/api/v1/admin/')) adminRequests.push(request.url())
    })
    const name = unique('personal')
    const calendar = await apiFetch(guestPage, 'POST', '/api/v1/calendars', { data: { name } })
    expect(calendar.status()).toBe(201)
    await guestPage.goto('/app/settings/data')
    await expect(guestPage.getByRole('heading', { name: '我的数据' })).toBeVisible()
    await expect(guestPage.getByText(name, { exact: true }).first()).toBeVisible()
    await guestPage.getByRole('tab', { name: '历史记录' }).click()
    await expect(guestPage.getByText('还没有修改记录')).toBeVisible()
    await guestPage.goto('/app/settings/external-sync')
    await guestPage.getByRole('button', { name: '添加同步源' }).click()
    await expect(guestPage.locator('#sync-url')).toBeVisible()
    expect(adminRequests).toEqual([])

    await guestPage.goto('/admin/settings')
    await expect(guestPage).toHaveURL(/\/forbidden/)
    await expect(guestPage.getByTestId('settings-save-all')).toHaveCount(0)
    expect(adminRequests).toEqual([])

    await guestPage.goto('/admin')
    await expect(guestPage).toHaveURL(/\/forbidden/, { timeout: 15_000 })
    await expect(guestPage.getByRole('heading', { name: '没有管理权限' })).toBeVisible()
    await expect(guestPage.getByText('当前账号不是管理员，无法打开管理后台。')).toBeVisible()
  } finally {
    await guest.close()
    try {
      await deleteAdminUser(page, created.id)
    } catch {
      await disableAdminUser(page, created.id)
    }
  }
})

test('同一浏览器在管理员和普通账号间切换，日历偏好互不覆盖', async ({ page, isMobile }) => {
  test.skip(isMobile, '桌面用户菜单')
  await loginViaUi(page)
  const username = unique('switch').replaceAll('-', '').slice(0, 32)
  const password = 'e2e-guest-pass'
  const created = await createNonAdminUser(page, username, password)
  const snap = page.locator('#settings-calendar-snap-minutes')
  try {
    await page.goto('/app/settings/appearance')
    await snap.fill('17')
    await snap.blur()
    await logoutViaUi(page)
    await loginViaUi(page, username, password)
    await page.goto('/app/settings/appearance')
    await expect(snap).toHaveValue('5')
    await snap.fill('9')
    await snap.blur()
    await logoutViaUi(page)
    await loginViaUi(page)
    await page.goto('/app/settings/appearance')
    await expect(snap).toHaveValue('17')
  } finally {
    if ((await page.request.get('/api/v1/admin/system')).status() !== 200) {
      await page.context().clearCookies()
      await loginViaUi(page)
    }
    await deleteAdminUser(page, created.id)
  }
})

test('管理员离线后被降权，同步核验结束前保持只读，随后关闭后台', async ({
  page,
  browser,
  baseURL,
}) => {
  await loginViaUi(page)
  const username = unique('offlineadmin').replaceAll('-', '').slice(0, 32)
  const password = unique('synthetic-pass')
  const user = await createNonAdminUser(page, username, password)
  const client = await browser.newContext({ baseURL, locale: 'zh-CN', timezoneId: 'Asia/Shanghai' })
  let release!: () => void
  const pending = new Promise<void>((resolve) => {
    release = resolve
  })
  try {
    const setAdmin = async (isAdmin: boolean) => {
      const response = await apiFetch(page, 'PATCH', '/api/v1/admin/users/' + user.id, {
        data: { is_admin: isAdmin },
      })
      expect(response.status()).toBe(200)
    }
    await setAdmin(true)
    const admin = await client.newPage()
    await loginViaUi(admin, username, password)
    await admin.goto('/admin/settings')
    const save = admin.getByTestId('settings-save-all')
    await expect(save).toBeVisible()
    // 调度开关的 on_change 需要二次确认，离线点击既不能弹框也不能写入。
    const scheduler = admin.getByRole('switch', { name: /APScheduler/ })
    if (!(await scheduler.isVisible()))
      await admin.getByRole('button', { name: 'scheduler', exact: true }).click()
    await scheduler.click()
    await expect(save).toBeEnabled()
    await client.setOffline(true)
    await admin.evaluate(() => window.dispatchEvent(new Event('offline')))
    const warning = admin.getByTestId('offline-banner')
    await expect(warning).toBeVisible()
    await setAdmin(false)
    let checking!: () => void
    const requested = new Promise<void>((resolve) => {
      checking = resolve
    })
    await admin.route('**/api/v1/auth/me', async (route) => {
      checking()
      await pending
      await route.continue()
    })
    const writes: string[] = []
    admin.on('request', (req) => {
      if (!['GET', 'OPTIONS', 'HEAD'].includes(req.method())) writes.push(req.method())
    })
    await client.setOffline(false)
    await warning.getByRole('button').click()
    await requested
    await expect(warning).toBeVisible()
    await expect(save).toBeDisabled()
    await expect(scheduler).toBeDisabled()
    await save.evaluate((element: HTMLButtonElement) => element.click())
    await expect(admin.getByRole('alertdialog')).toHaveCount(0)
    expect(writes).toEqual([])
    release()
    await expect(admin).toHaveURL(/\/forbidden/)
    await expect(save).toHaveCount(0)
    expect(writes).toEqual([])
  } finally {
    release()
    await client.close()
    await deleteAdminUser(page, user.id)
  }
})
