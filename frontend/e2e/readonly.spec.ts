import { expect, test } from '@playwright/test'

import { loginAndOpen } from './helpers/auth'
import { revealAppSidebar, waitForCalendar } from './helpers/ui'

test('侧栏 Highlights 有只读标记', async ({ page }) => {
  await loginAndOpen(page, '/app/calendar?view=week')
  await waitForCalendar(page)
  await revealAppSidebar(page)
  const highlights = page.locator('label').filter({ hasText: 'Highlights' })
  await expect(highlights.getByRole('checkbox', { name: 'Highlights' })).toBeVisible({ timeout: 15_000 })
  await expect(highlights.getByLabel('只读日历')).toBeVisible()
})
