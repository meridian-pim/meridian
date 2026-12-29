import { expect, test, type Locator } from '@playwright/test'

import { apiJson } from './helpers/api'
import { loginAndOpen } from './helpers/auth'
import { unique } from './helpers/unique'

const records = '/api/v1/time-records'
type Segment = {
  id: number
  description: string
  started_at: string
  ended_at: string | null
  paused: boolean
}

test('当天计时、跨刷新续计和专注模式共享真实工时段', async ({ page }) => {
  const title = unique('工时回归')
  const trigger = page.getByTestId('focus-mode-button')
  const top = page.getByTestId('top-timer')
  const menu = page.getByTestId('timer-menu')
  const focus = page.getByTestId('focus-mode-overlay')
  const card = page.getByTestId('time-actual').filter({ hasText: title })
  const row = menu.getByRole('listitem').filter({ hasText: title })
  const button = (name: string, area: Locator) => area.getByRole('button', { name, exact: true })

  const created = new Set<number>()
  // 先监听真实响应再点击，后续只操作本用例创建的记录。
  async function submit(control: Locator, path: string): Promise<Segment> {
    const [response] = await Promise.all([
      page.waitForResponse(
        (r) => new URL(r.url()).pathname === path && r.request().method() === 'POST',
      ),
      control.click(),
    ])
    expect(response.ok(), path + ' HTTP ' + response.status()).toBe(true)
    const row: Segment = await response.json()
    created.add(row.id)
    expect(row.description).toBe(title)
    return row
  }
  const read = (id: number) => apiJson<Segment>(page, 'GET', records + '/' + id)
  const actions = (id: number) => records + '/' + id + '/actions'
  await loginAndOpen(page, '/app/time')
  try {
    await page.getByRole('button', { name: '新建工时', exact: true }).click()
    await page.getByLabel('描述', { exact: true }).fill(title)
    await expect(page.getByRole('checkbox', { name: '仍在计时' })).toBeChecked()
    const first = await submit(page.getByRole('button', { name: '保存', exact: true }), records)
    await expect(card.getByTestId('time-live')).toBeVisible()
    await expect(top).toBeVisible()

    // 在顶栏变秒后错开半秒打开菜单。逐帧同一次读取，避免两次跨进程取值跨秒。
    await expect(top).not.toHaveText(await top.innerText())
    const openAt = await page.evaluate(() => performance.now() + 475)
    await page.waitForFunction((when) => performance.now() >= when, openAt)
    await trigger.click()
    const timer = row.getByTestId('record-elapsed')
    await expect(timer).toBeVisible()
    await timer.evaluate((elapsed) => {
      const primary = document.querySelector('[data-testid="top-timer"]')
      if (!primary) throw new Error('顶栏缺少主计时')
      // 秒钟停走或不再派发动画帧时也要尽早失败，给 finally 留出清理时间。
      return new Promise<void>((resolve, reject) => {
        const ticks = new Set<string>()
        let frame = requestAnimationFrame(sample)
        const deadline = setTimeout(() => {
          cancelAnimationFrame(frame)
          reject(new Error('8 秒内未观察到四个不同秒值'))
        }, 8000)

        function sample() {
          const header = primary?.textContent?.trim()
          const item = elapsed.textContent?.trim()
          if (!primary?.isConnected || !elapsed.isConnected || !header || header !== item) {
            clearTimeout(deadline)
            reject(new Error('顶栏和菜单秒数不一致或已卸载：' + header + '/' + item))
            return
          }
          ticks.add(header)
          if (ticks.size < 4) {
            frame = requestAnimationFrame(sample)
            return
          }
          clearTimeout(deadline)
          resolve()
        }
      })
    })

    const paused = await submit(button('暂停', row), actions(first.id))
    expect(paused.paused).toBe(true)
    expect(paused.ended_at).toBeTruthy()
    await expect(button('继续', row)).toBeVisible()
    await page.reload()
    await trigger.click()
    await expect(button('继续', row)).toBeVisible()
    const resumed = await submit(button('继续', row), actions(first.id))
    expect(resumed.id).not.toBe(first.id)
    expect(resumed.ended_at).toBeNull()
    await expect(button('暂停', row)).toBeVisible()
    await menu.getByTestId('enter-focus').click()
    await expect(focus).toContainText(title)
    await expect(focus.getByTestId('focus-mode-timer')).toBeVisible()
    await button('退出专注模式', focus).click()
    await expect(focus).toBeHidden()
    await expect(trigger).toBeFocused()

    await trigger.click()
    const finished = await submit(button('结束', row), actions(resumed.id))
    expect(finished.id).toBe(resumed.id)
    expect(finished.ended_at).toBeTruthy()
    await expect(row).toHaveCount(0)
    await expect(top).toBeHidden()
    // 用服务端返回的实际区间查询，跨午夜时两段可分属不同的日期。
    const range = new URLSearchParams({
      start: first.started_at,
      end: finished.ended_at!,
      limit: '100',
    })
    const result = await apiJson<{ items: Segment[] }>(page, 'GET', records + '?' + range)
    const segments = result.items.filter((item) => item.description === title)
    expect(segments).toHaveLength(2)
    expect(segments.map((item) => item.id)).toEqual(expect.arrayContaining([first.id, resumed.id]))
    const left = await read(first.id)
    const right = await read(resumed.id)
    expect(left).toMatchObject({
      description: title,
      started_at: first.started_at,
      ended_at: paused.ended_at,
      paused: false,
    })
    expect(right).toMatchObject({
      description: title,
      started_at: resumed.started_at,
      ended_at: finished.ended_at,
      paused: false,
    })
    expect(Date.parse(left.ended_at!)).toBeGreaterThan(Date.parse(left.started_at))
    expect(Date.parse(right.started_at)).toBeGreaterThan(Date.parse(left.ended_at!))
    expect(Date.parse(right.ended_at!)).toBeGreaterThan(Date.parse(right.started_at))
  } finally {
    for (const id of created) await apiJson(page, 'DELETE', records + '/' + id)
  }
})
