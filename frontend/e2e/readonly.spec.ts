import { expect, test } from '@playwright/test'

import { createNonAdminUser, deleteAdminUser } from './helpers/api'
import { loginViaUi } from './helpers/auth'
import { revealAppSidebar, waitForCalendar } from './helpers/ui'
import { unique } from './helpers/unique'

test('新用户侧栏 Highlights 有只读标记', async ({ page, browser }) => {
  await loginViaUi(page)
  const username = unique('readonly')
  const user = await createNonAdminUser(page, username, 'password-ok')
  const context = await browser.newContext()
  try {
    const userPage = await context.newPage()
    await loginViaUi(userPage, username, 'password-ok')
    await userPage.goto('/app/calendar?view=week')
    await waitForCalendar(userPage)
    await revealAppSidebar(userPage)
    const highlights = userPage.locator('label').filter({ hasText: 'Highlights' })
    await expect(highlights.getByRole('checkbox', { name: 'Highlights' })).toBeVisible({
      timeout: 15_000,
    })
    await expect(highlights.getByLabel('只读日历')).toBeVisible()
  } finally {
    await context.close()
    await deleteAdminUser(page, user.id)
  }
})
