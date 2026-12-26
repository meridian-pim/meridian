import { expect, test, type Page } from '@playwright/test'

import { deleteTasksMatching } from './helpers/api'
import { loginAndOpen } from './helpers/auth'
import { openNewItem } from './helpers/ui'
import { unique } from './helpers/unique'

async function createTaskFromTopbar(page: Page, title: string): Promise<void> {
  await openNewItem(page, '任务')
  await expect(page.getByRole('heading', { name: '新建待办' })).toBeVisible({ timeout: 20_000 })
  await page.locator('#task-title').fill(title)
  await page.getByRole('button', { name: '保存' }).click()
  const detail = page.getByRole('dialog', { name: '待办详情' })
  await expect(detail).toBeVisible()
  await detail.getByRole('button', { name: '关闭' }).click()
  await expect(detail).toBeHidden()
}

test('无日期待办添加后立刻出现，勾选后进入已完成', async ({ page, isMobile }) => {
  const title = unique('e2etodo')
  await loginAndOpen(page, '/app/tasks?view=all')
  try {
    await createTaskFromTopbar(page, title)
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

test('今天视图无日期待办出现在没有截止日期，勾选完成仍留在列表', async ({ page }) => {
  const title = unique('e2etoday')
  await loginAndOpen(page, '/app/tasks?view=today')
  try {
    await createTaskFromTopbar(page, title)
    const row = page.getByRole('listitem').filter({ hasText: title })
    await expect(row).toBeVisible({ timeout: 15_000 })
    await expect(page.getByRole('button', { name: /^没有截止日期/ })).toBeVisible()

    await row.getByRole('checkbox', { name: '标为完成' }).click()
    await expect(row).toBeVisible()
    await expect(row).toHaveAttribute('data-completed', 'true')
    await expect(page.getByRole('button', { name: '撤销' })).toBeVisible()
  } finally {
    await deleteTasksMatching(page, title).catch(() => undefined)
  }
})
