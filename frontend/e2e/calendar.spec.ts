import { expect, test } from '@playwright/test'

import {
  createDailyEvent,
  createVisibleEvent,
  fillLabeled,
  openWeekCalendar,
} from './helpers/calendar'
import { deleteEventsMatching } from './helpers/api'
import { loginViaUi } from './helpers/auth'
import { waitForCalendar } from './helpers/ui'
import { unique } from './helpers/unique'

test.describe.configure({ timeout: 90_000 })

test('日历周视图能打开', async ({ page }) => {
  await loginViaUi(page)
  await page.goto('/app/calendar?view=week')
  await waitForCalendar(page)
  await expect(
    page.getByTestId('calendar-toolbar').getByRole('button', { name: '周', exact: true }),
  ).toBeVisible()
})

test('周视图新建事件后网格里能看到', async ({ page, isMobile }) => {
  test.skip(isMobile, '窄屏周视图全天格太窄，标题会被裁成不可见；创建路径在桌面覆盖')
  const title = unique('e2e-evt')
  await loginViaUi(page)
  await openWeekCalendar(page)
  try {
    await createVisibleEvent(page, title)
  } finally {
    await deleteEventsMatching(page, title).catch(() => undefined)
  }
})

test('编辑重复事件会弹出范围框，可确认仅此次', async ({ page, isMobile }) => {
  test.skip(isMobile, '重复范围对话框只在桌面覆盖')
  const title = unique('e2e-rrule')
  await loginViaUi(page)
  await openWeekCalendar(page)
  try {
    await createDailyEvent(page, title)
    const pageErrors: string[] = []
    page.on('pageerror', (error) => pageErrors.push(error.message))

    await page.getByTestId('calendar-engine').getByText(title).first().click()
    const details = page.getByRole('heading', { name: '事件详情' })
    await expect(details).toBeVisible()
    await page.getByRole('button', { name: '编辑', exact: true }).click()

    const edit = page.getByTestId('item-editor')
    await expect(edit.getByRole('heading', { name: '编辑事件' })).toBeVisible({ timeout: 20_000 })
    const edited = `${title}-this`
    await fillLabeled(edit.getByLabel('添加标题'), edited)
    const patched = page.waitForResponse(
      (res) => res.request().method() === 'PATCH' && res.url().includes('/api/v1/events/'),
      { timeout: 20_000 },
    )
    await edit.getByRole('button', { name: '保存' }).click()

    const scope = page.getByTestId('recurrence-scope-dialog')
    await expect(scope).toBeVisible()
    await expect(scope.getByText('仅此次')).toBeVisible()
    await expect(scope.getByText('此次及以后')).toBeVisible()
    await expect(scope.getByText('全部')).toBeVisible()
    // 默认就是「仅此次」，点标签会被下层编辑器遮罩拦截
    await page.getByTestId('recurrence-scope-confirm').click()
    const patchRes = await patched
    const patchBody = patchRes.request().postData() ?? ''
    expect(
      patchRes.ok(),
      `仅此次保存失败: ${patchRes.status()} ${await patchRes.text()} body=${patchBody}`,
    ).toBeTruthy()
    expect(JSON.parse(patchBody) as { summary?: string; scope?: string }).toMatchObject({
      summary: edited,
      scope: 'this',
    })
    await expect(scope).toBeHidden({ timeout: 15_000 })
    await expect(page.getByRole('heading', { name: '编辑事件' })).toBeHidden()
    // 仅此次只改当前实例；发生列表仍会留下系列标题。范围框 + PATCH scope=this 即验收。
    await expect(page.getByTestId('calendar-engine').getByText(title).first()).toBeVisible()
    expect(pageErrors).toEqual([])
  } finally {
    await deleteEventsMatching(page, title).catch(() => undefined)
  }
})
