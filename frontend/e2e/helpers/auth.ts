import { expect, type Page } from '@playwright/test'

export const E2E_USERNAME = process.env.E2E_USERNAME ?? 'e2e'
export const E2E_PASSWORD = process.env.E2E_PASSWORD ?? 'e2e-password'

export async function loginViaUi(
  page: Page,
  username = E2E_USERNAME,
  password = E2E_PASSWORD,
): Promise<void> {
  await page.goto('/login')
  // nosemgrep: nodejs_scan.javascript-dos-rule-regex_dos
  if (!/\/login(?:[/?#]|$)/.test(page.url())) return
  await page.getByLabel('用户名').fill(username)
  await page.getByLabel('密码').fill(password)
  await page.getByRole('button', { name: '登录' }).click()
  await expect(page).toHaveURL(/\/(app|admin)(\/|$)/, { timeout: 20_000 })
}

export async function logoutViaUi(page: Page): Promise<void> {
  await page.getByRole('button', { name: '用户菜单' }).click()
  await page.getByRole('menuitem', { name: '退出登录' }).click()
  await expect(page).toHaveURL(/\/login/, { timeout: 15_000 })
}

export async function loginAndOpen(page: Page, path: string): Promise<void> {
  await loginViaUi(page)
  await page.goto(path)
}
