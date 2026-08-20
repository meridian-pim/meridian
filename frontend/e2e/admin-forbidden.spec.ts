import { expect, test } from '@playwright/test'

import { createNonAdminUser, deleteAdminUser, disableAdminUser } from './helpers/api'
import { loginViaUi } from './helpers/auth'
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
