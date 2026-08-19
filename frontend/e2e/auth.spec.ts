import { expect, test } from '@playwright/test'

import { E2E_PASSWORD, E2E_USERNAME } from './helpers/auth'

test('未登录访问 /app 会跳到登录页', async ({ page }) => {
  await page.goto('/app')
  await expect(page).toHaveURL(/\/login/)
  await expect(page.getByRole('heading', { name: '登录' })).toBeVisible()
  await expect(page.getByLabel('用户名')).toBeVisible()
})

test('用 e2e 账号登录后进入 /app', async ({ page }) => {
  await page.goto('/login')
  await page.getByLabel('用户名').fill(E2E_USERNAME)
  await page.getByLabel('密码').fill(E2E_PASSWORD)
  await page.getByRole('button', { name: '登录' }).click()
  await expect(page).toHaveURL(/\/app/, { timeout: 20_000 })
  await expect(page.getByText('Meridian').first()).toBeVisible()
})
