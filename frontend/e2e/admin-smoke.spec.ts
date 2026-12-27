import { expect, test } from '@playwright/test'

import { loginViaUi } from './helpers/auth'
import { goToAdminFromUserMenu } from './helpers/ui'

test.describe('管理端冒烟', () => {
  test.skip(({ isMobile }) => isMobile, '管理端宽表只在桌面覆盖')

  test('管理员能从应用进入 /admin，并打开用户与 DAV 页', async ({ page }) => {
    await loginViaUi(page)
    await goToAdminFromUserMenu(page)
    await expect(page.getByRole('heading', { name: '系统状态' })).toBeVisible({ timeout: 20_000 })

    await page.goto('/admin/users')
    await expect(page.getByRole('heading', { name: '用户与凭证' })).toBeVisible({ timeout: 15_000 })
    await expect(page.getByRole('tab', { name: '用户' })).toBeVisible()

    await page.goto('/admin/dav')
    await expect(page.getByRole('heading', { name: 'DAV 访问' })).toBeVisible({ timeout: 15_000 })
    await expect(page.getByRole('heading', { name: 'DAV 客户端访问' })).toBeVisible()
    // 新数据库没有 DAV 客户端访问记录时显示空状态。
    await expect(
      page
        .getByText('还没有客户端访问记录')
        .or(page.getByText('apple'))
        .or(page.getByText('default'))
        .first(),
    ).toBeVisible({ timeout: 15_000 })

    await expect(page.locator('#admin-resource-id')).toHaveCount(0)
    await expect(page.getByText('Highlights')).toHaveCount(0)
    await page.goto('/app/settings/data')
    const highlights = page.getByRole('row').filter({ hasText: 'Highlights' }).first()
    await expect(highlights).toBeVisible()
    await expect(highlights.getByRole('button', { name: '删除' })).toHaveCount(0)

    const writable = page
      .getByRole('row')
      .filter({ hasText: '本地' })
      .filter({ hasNotText: 'Highlights' })
      .first()
    await expect(writable.getByRole('button', { name: '删除' })).toBeVisible()
  })
})
