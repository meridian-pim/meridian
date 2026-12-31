import { expect, test } from '@playwright/test'

import { listDavCredentials, revokeDavCredential } from './helpers/api'
import { E2E_USERNAME, loginAndOpen } from './helpers/auth'
import { unique } from './helpers/unique'

test.describe('签发 DAV 应用密码', () => {
  test.skip(({ isMobile }) => isMobile, '签发密码只在桌面覆盖')

  test('签发后明文只显示一次，吊销后不可再用于 DAV', async ({ page, request }) => {
    const label = unique('e2e-dav')
    await loginAndOpen(page, '/app/settings/security')
    const dav = page
      .locator('section')
      .filter({
        has: page.getByRole('heading', { name: 'DAV 应用密码', exact: true }),
      })
      .last()
    const issueButton = dav.getByRole('button', { name: '创建凭据' }).first()
    await expect(issueButton).toBeVisible({ timeout: 15_000 })
    await issueButton.click()
    const issue = page.getByRole('dialog', { name: '创建 DAV 应用密码' })
    await expect(issue).toBeVisible()
    await issue.getByLabel('名称').fill(label)
    await issue.getByRole('button', { name: '创建凭据' }).click()

    const secret = page.getByTestId('one-time-secret')
    await expect(secret).toBeVisible({ timeout: 15_000 })
    const plaintext = (await secret.textContent())?.trim() ?? ''
    expect(plaintext.length).toBeGreaterThan(8)
    await page.getByRole('button', { name: '我已保存，关闭' }).click()
    await expect(secret).toBeHidden()
    if (plaintext) {
      await expect(page.getByText(plaintext, { exact: true })).toHaveCount(0)
    }
    await expect(dav.getByText(label)).toBeVisible()

    try {
      const credential = (await listDavCredentials(page)).find((item) => item.label === label)
      expect(credential).toBeDefined()
      if (!credential) throw new Error('找不到新建的 DAV 凭据')
      const authorization = `Basic ${Buffer.from(`${E2E_USERNAME}:${plaintext}`).toString('base64')}`
      const davRequest = () =>
        request.fetch('/dav/', {
          method: 'PROPFIND',
          headers: { Authorization: authorization, Depth: '0' },
        })
      expect((await davRequest()).status()).toBe(207)
      const row = dav.getByRole('row').filter({ hasText: label })
      const publicNumber = row.getByText(/^公开编号 · /)
      await expect(publicNumber).toBeVisible()
      const id = (await publicNumber.innerText()).match(/^公开编号 · (\d{4,}) · v\d+$/)?.[1]
      if (!id) throw new Error('无法读取目标 DAV 凭据的公开编号')
      const suffix = id.slice(-4)
      await row.getByRole('button', { name: '打开操作菜单' }).click()
      await page.getByRole('menuitem', { name: '撤销', exact: true }).click()

      const warning = page.getByRole('dialog', { name: '撤销凭据 · 第一步' })
      await expect(warning.getByText(label, { exact: true })).toBeVisible()
      await expect(warning.getByText(/^公开编号 · /)).toHaveText(`公开编号 · ${id}`)
      await warning.getByRole('button', { name: '继续撤销' }).click()

      const confirmation = page.getByRole('dialog', { name: '确认撤销' })
      const confirm = confirmation.getByRole('button', { name: '确认撤销' })
      await expect(confirm).toBeDisabled()
      const input = confirmation.getByLabel(`请输入公开编号末四位 ${suffix} 确认`)
      await input.fill(suffix === '0000' ? '0001' : '0000')
      await expect(confirm).toBeDisabled()
      await input.fill(suffix)
      await expect(confirm).toBeEnabled()
      await confirm.click()
      await expect(row.getByText('已吊销', { exact: true })).toBeVisible()
      await expect
        .poll(
          async () =>
            (await listDavCredentials(page)).find((item) => item.id === credential.id)?.revoked_at,
        )
        .toBeTruthy()
      expect((await davRequest()).status()).toBe(401)
      await page.reload()
      await expect(row.getByText('已吊销', { exact: true })).toBeVisible()
      expect(
        (await listDavCredentials(page)).find((item) => item.id === credential.id)?.revoked_at,
      ).toBeTruthy()
      expect((await davRequest()).status()).toBe(401)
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
