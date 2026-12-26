import { expect, test } from '@playwright/test'

import {
  createDailyEvent,
  createVisibleEvent,
  fillLabeled,
  openWeekCalendar,
} from './helpers/calendar'
import { deleteEventsMatching, listEventsMatching } from './helpers/api'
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
    await page.reload()
    await waitForCalendar(page)
    const occurrences = await listEventsMatching(page, title)
    expect(occurrences.filter((item) => item.summary === edited)).toHaveLength(1)
    expect(occurrences.filter((item) => item.summary === title).length).toBeGreaterThan(1)
    expect(pageErrors).toEqual([])
  } finally {
    await deleteEventsMatching(page, title).catch(() => undefined)
  }
})

for (const scenario of [
  { scope: 'this_and_future', label: '此次及以后', allDay: true },
  { scope: 'this_and_future', label: '此次及以后', allDay: false },
  { scope: 'all', label: '全部', allDay: true },
] as const) {
  test(`编辑${scenario.allDay ? '全天' : '定时'}重复事件的「${scenario.label}」并刷新验证`, async ({
    page,
    isMobile,
  }) => {
    test.skip(isMobile, '重复范围对话框只在桌面覆盖')
    const title = unique('e2e-rrule-range')
    const edited = `${title}-edited`
    await loginViaUi(page)
    await openWeekCalendar(page)
    try {
      await createDailyEvent(page, title, scenario.allDay)
      // 下一周一定有此前和此后的实例，包括当天恰逢周末的情况。
      await page.getByTestId('calendar-toolbar').getByRole('button', { name: '下一页' }).click()
      const engine = page.getByTestId('calendar-engine')
      await expect(engine.getByText(title).first()).toBeVisible()
      const before = await listEventsMatching(page, title)
      await engine.getByText(title).first().click()
      await expect(page.getByRole('heading', { name: '事件详情' })).toBeVisible()
      await page.getByRole('button', { name: '编辑', exact: true }).click()
      const editor = page.getByTestId('item-editor')
      await expect(editor.getByRole('heading', { name: '编辑事件' })).toBeVisible()
      await fillLabeled(editor.getByLabel('添加标题'), edited)
      const patched = page.waitForResponse(
        (res) => res.request().method() === 'PATCH' && res.url().includes('/api/v1/events/'),
        { timeout: 20_000 },
      )
      await editor.getByRole('button', { name: '保存' }).click()
      const dialog = page.getByTestId('recurrence-scope-dialog')
      await expect(dialog).toBeVisible()
      await dialog.getByRole('radio', { name: scenario.label, exact: true }).check()
      await page.getByTestId('recurrence-scope-confirm').click()
      const response = await patched
      const body = response.request().postDataJSON() as {
        summary: string
        scope: string
        recurrence_id?: string | null
      }
      expect(response.ok(), `保存失败: ${response.status()} ${await response.text()}`).toBeTruthy()
      expect(body).toMatchObject({ summary: edited, scope: scenario.scope })
      await expect(dialog).toBeHidden()
      await expect(engine.getByText(edited).first()).toBeVisible()

      let anchor: string | undefined
      if (scenario.scope === 'this_and_future') {
        expect(body.recurrence_id).toBeTruthy()
        anchor = before.find((item) => item.recurrence_id === body.recurrence_id)?.instance_start
        expect(anchor, '拆分点必须对应修改前的实例').toBeTruthy()
      }
      await page.reload()
      await waitForCalendar(page)
      await expect(engine.getByText(edited).first()).toBeVisible()
      const after = await listEventsMatching(page, title)
      const previous = before.filter((item) => item.instance_start)
      expect(previous.length).toBeGreaterThan(7)
      if (anchor) {
        expect(previous.some((item) => item.instance_start! < anchor!)).toBe(true)
        expect(previous.some((item) => item.instance_start! >= anchor!)).toBe(true)
      }
      for (const occurrence of previous) {
        const actual = after.filter((item) => item.instance_start === occurrence.instance_start)
        expect(actual, `实例 ${occurrence.instance_start} 应恰好存在一次`).toHaveLength(1)
        expect(actual[0]!.summary).toBe(
          anchor && occurrence.instance_start! < anchor ? title : edited,
        )
      }
    } finally {
      await deleteEventsMatching(page, title).catch(() => undefined)
    }
  })
}
