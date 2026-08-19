import { expect, test } from '@playwright/test'

// 冒烟：应用能起来、静态资源能加载、根路径会落到 /app 或 /login。
// 业务流程见同目录其它 spec（登录、日历、待办、联系人、管理端）。
test('应用可加载', async ({ page }) => {
  await page.goto('/')
  await expect(page).toHaveURL(/\/(app|login)/)
  await expect(page.locator('#app')).toBeAttached()
})
