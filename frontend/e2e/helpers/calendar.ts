import { expect, type Locator, type Page } from '@playwright/test'

import { listEventsMatching } from './api'
import { closeCreatedDetail, openNewItem, waitForCalendar, waitForOwnFiniteAnimations } from './ui'

/** 浏览器时区下的「2026年8月19日」，对齐 FullCalendar zh-cn 格子名。 */
export async function todayZh(page: Page): Promise<string> {
  return page.evaluate(() => {
    const d = new Date()
    return `${d.getFullYear()}年${d.getMonth() + 1}月${d.getDate()}日`
  })
}

export async function ensureWeekView(page: Page): Promise<void> {
  await waitForCalendar(page)
  const week = page.getByTestId('calendar-toolbar').getByRole('button', { name: '周', exact: true })
  await expect(week).toBeVisible()
  const pressed = (await week.getAttribute('aria-pressed')) === 'true'
  if (!pressed) await week.click()
}

export async function openWeekCalendar(page: Page): Promise<void> {
  await page.goto('/app/calendar?view=week')
  await ensureWeekView(page)
}

export async function fillLabeled(field: Locator, title: string): Promise<void> {
  await expect(field).toBeVisible()
  await field.click()
  await field.fill(title)
  await expect(field).toHaveValue(title)
}

function isCreateEventPost(response: {
  url: () => string
  request: () => { method: () => string }
}): boolean {
  const path = new URL(response.url()).pathname.replace(/\/$/, '')
  return path.endsWith('/api/v1/events') && response.request().method() === 'POST'
}

async function clickTodaysAllDayCell(page: Page): Promise<void> {
  const day = await todayZh(page)
  const cell = page.getByRole('row', { name: /^全天/ }).getByRole('gridcell', { name: day })
  await expect(cell).toBeVisible({ timeout: 15_000 })
  // 空周的空状态覆盖日历网格，此时使用其新建入口。
  const emptyCreate = page.getByRole('button', { name: '新建事件', exact: true })
  if (await emptyCreate.isVisible()) {
    await emptyCreate.click()
    return
  }
  try {
    await cell.click({ timeout: 3_000 })
  } catch (error) {
    if (!(await emptyCreate.isVisible())) throw error
    await emptyCreate.click()
  }
  const createEvent = page.getByRole('menuitem', { name: '新建事件', exact: true })
  await expect(createEvent.or(page.getByLabel('添加标题'))).toBeVisible()
  if (await createEvent.isVisible()) await createEvent.click()
}

async function waitForTitleField(page: Page, timeout = 5_000): Promise<boolean> {
  try {
    await page.getByLabel('添加标题').waitFor({ state: 'visible', timeout })
    return true
  } catch {
    return false
  }
}

async function expandEditorAdvanced(editor: Locator): Promise<void> {
  const freq = editor.getByRole('combobox', { name: '重复' })
  if (await freq.isVisible()) return
  await editor.getByRole('button', { name: '更多选项' }).click()
  await expect(freq).toBeVisible()
}

/** 点今天全天格打开快速添加；打不开再走完整编辑器。 */
export async function createVisibleEvent(page: Page, title: string): Promise<void> {
  await clickTodaysAllDayCell(page)
  const posted = page.waitForResponse(isCreateEventPost, { timeout: 20_000 })
  expect(await waitForTitleField(page)).toBe(true)
  await fillLabeled(page.getByLabel('添加标题'), title)
  await page.getByRole('button', { name: '保存' }).click()

  const response = await posted
  expect(response.ok(), `创建事件失败: ${response.status()} ${await response.text()}`).toBeTruthy()
  await expectEventOnCalendar(page, title)
}

export async function createDailyEvent(page: Page, title: string, allDay = true): Promise<void> {
  await openNewItem(page, '事件')

  const editor = page.getByTestId('item-editor')
  await expect(editor.getByRole('heading', { name: '新建事件' })).toBeVisible({ timeout: 20_000 })
  await fillLabeled(editor.getByLabel('添加标题'), title)
  if (allDay) await editor.getByRole('switch', { name: '全天' }).check()
  await expandEditorAdvanced(editor)

  const freq = editor.getByRole('combobox', { name: '重复' })
  await expect(freq).toBeVisible()
  await freq.click()
  const daily = page.getByRole('option', { name: '每天' })
  const listbox = page.getByRole('listbox').filter({ has: daily })
  await waitForOwnFiniteAnimations(listbox)
  await daily.click()
  await expect(freq).toContainText('每天')

  const posted = page.waitForResponse(isCreateEventPost, { timeout: 20_000 })
  await editor.getByRole('button', { name: '保存' }).click()
  const response = await posted
  expect(
    response.ok(),
    `创建重复事件失败: ${response.status()} ${await response.text()}`,
  ).toBeTruthy()
  await expectEventOnCalendar(page, title)
  await closeCreatedDetail(page, '事件详情')
}

export async function expectEventOnCalendar(page: Page, title: string): Promise<void> {
  let hits: Awaited<ReturnType<typeof listEventsMatching>> = []
  await expect
    .poll(
      async () => {
        hits = await listEventsMatching(page, title)
        return hits.length
      },
      { timeout: 20_000 },
    )
    .toBeGreaterThan(0)

  const engine = page.getByTestId('calendar-engine')
  try {
    await expect(engine.getByText(title).first()).toBeVisible({ timeout: 15_000 })
  } catch {
    throw new Error(`日历网格没有「${title}」。API 命中 ${JSON.stringify(hits, null, 2)}`)
  }
}
