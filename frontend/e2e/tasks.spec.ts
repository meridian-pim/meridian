import { expect, test } from '@playwright/test'

import { deleteTasksMatching } from './helpers/api'
import { loginAndOpen } from './helpers/auth'
import { unique } from './helpers/unique'

test('无日期待办添加后立刻出现，勾选后进入已完成', async ({ page, isMobile }) => {
  const title = unique('e2etodo')
  await loginAndOpen(page, '/app/tasks?view=all')
  const add = page.getByLabel('添加待办')
  await expect(add).toBeEnabled({ timeout: 20_000 })
  try {
    await add.fill(title)
    await page.getByRole('button', { name: '添加待办' }).click()
    const row = page.getByRole('listitem').filter({ hasText: title })
    await expect(row).toBeVisible({ timeout: 15_000 })
    await expect(page.getByRole('button', { name: /^没有截止日期/ })).toBeVisible()

    await row.getByRole('checkbox', { name: '标为完成' }).click()

    if (isMobile) {
      await page.goto('/app/tasks?view=completed')
    } else {
      await page.getByRole('tab', { name: '已完成' }).click()
    }
    await expect(page).toHaveURL(/view=completed/)
    await expect(page.getByText(title, { exact: true })).toBeVisible({ timeout: 15_000 })
  } finally {
    await deleteTasksMatching(page, title).catch(() => undefined)
  }
})
