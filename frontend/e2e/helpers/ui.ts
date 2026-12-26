import { expect, type Page } from '@playwright/test'

export async function waitForCalendar(page: Page): Promise<void> {
  await expect(page.getByTestId('calendar-engine')).toBeVisible({ timeout: 30_000 })
  await expect(page.getByTestId('calendar-toolbar')).toBeVisible({ timeout: 15_000 })
}

export async function openNewItem(page: Page, kind: '事件' | '任务' | '联系人'): Promise<void> {
  await page.getByRole('button', { name: '新建', exact: true }).click()
  const item = page.getByRole('menuitem', { name: kind, exact: true })
  const menu = page.getByRole('menu').filter({ has: item })
  await expect(menu).toBeVisible()
  // 仅等待菜单自身正在运行的有限动画，不等待子元素或无限动画。
  await expect
    .poll(() =>
      menu.evaluate((element) =>
        element
          .getAnimations({ subtree: false })
          .some(
            (animation) =>
              animation.playState === 'running' &&
              Number.isFinite(animation.effect?.getComputedTiming().endTime),
          ),
      ),
    )
    .toBe(false)
  await item.click()
}

/** 日历页的 c 快捷键与「新建 → 事件」一样走 openCreate，避开双菜单。 */
export async function openCreateEventEditor(page: Page): Promise<void> {
  await page.getByTestId('calendar-toolbar').click()
  await page.keyboard.press('c')
}

/** 桌面侧栏默认开着；手机要先点「打开侧边栏」。 */
export async function revealAppSidebar(page: Page): Promise<void> {
  const open = page.getByRole('button', { name: '打开侧边栏' })
  if (await open.isVisible()) {
    await open.click()
    return
  }
  const more = page.getByRole('button', { name: '更多' })
  if (await more.isVisible()) await more.click()
}

export async function goToAdminFromUserMenu(page: Page): Promise<void> {
  await page.getByRole('button', { name: '用户菜单' }).click()
  await page.getByRole('menuitem', { name: '管理' }).click()
  await expect(page).toHaveURL(/\/admin/, { timeout: 15_000 })
}

/** 等待创建后的详情加载，再通过可见关闭按钮关闭分栏或抽屉。 */
export async function closeCreatedDetail(
  page: Page,
  title: '事件详情' | '待办详情',
): Promise<void> {
  const detail = page.getByTestId('detail-panel')
  await expect(detail.getByRole('heading', { name: title })).toBeVisible()
  await detail.getByRole('button', { name: '关闭' }).click()
  await expect(detail).toBeHidden()
  await expect(page.getByTestId('detail-overlay')).toBeHidden()
}
