import { expect, test } from '@playwright/test'

import { listDavCredentials, revokeDavCredential } from './helpers/api'
import { loginAndOpen } from './helpers/auth'
import { unique } from './helpers/unique'

test.describe('签发 DAV 应用密码', () => {
  test.skip(({ isMobile }) => isMobile, '签发密码只在桌面覆盖')

  test('签发后能看到一次性明文，关闭后再打开列表看不到', async ({ page }) => {
    const label = unique('e2e-dav')
    await loginAndOpen(page, '/admin/users')
    await page.getByRole('tab', { name: 'DAV 应用密码' }).click()
    const issueButton = page.getByRole('button', { name: '签发 DAV 应用密码' }).first()
    await expect(issueButton).toBeVisible({ timeout: 15_000 })
    await issueButton.click()
    const issue = page.getByRole('dialog', { name: '签发 DAV 应用密码' })
    await expect(issue).toBeVisible()
    const combo = issue.getByRole('combobox')
    await expect(combo).toBeVisible()
    if (!(await combo.textContent())?.trim()) {
      await combo.click()
      await page.getByRole('option').first().click()
    }
    await issue.getByLabel('标签').fill(label)
    await issue.getByRole('button', { name: '签发' }).click()

    const secret = page.getByTestId('one-time-secret')
    await expect(secret).toBeVisible({ timeout: 15_000 })
    const plaintext = (await secret.textContent())?.trim() ?? ''
    expect(plaintext.length).toBeGreaterThan(8)
    await page.getByRole('button', { name: '我已保存，关闭' }).click()
    await expect(secret).toBeHidden()
    if (plaintext) {
      await expect(page.getByText(plaintext, { exact: true })).toHaveCount(0)
    }
    await expect(page.getByText(label)).toBeVisible()

    try {
      const row = page.getByRole('row').filter({ hasText: label })
      await row.getByRole('button', { name: '打开操作菜单' }).click()
      await page.getByRole('menuitem', { name: '吊销' }).click()
      await page.getByRole('alertdialog').getByRole('button', { name: '吊销' }).click()
      await expect(row.getByRole('button', { name: '打开操作菜单' })).toHaveCount(0)
    } finally {
      const rows = await listDavCredentials(page)
      for (const item of rows) {
        if (item.label === label && !item.revoked_at) {
          await revokeDavCredential(page, item.id)
        }
      }
    }
  })
})
