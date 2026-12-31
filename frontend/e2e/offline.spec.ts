import { expect, test } from '@playwright/test'

import { apiFetch, deleteTasksMatching } from './helpers/api'
import { loginAndOpen } from './helpers/auth'
import { closeCreatedDetail, openNewItem } from './helpers/ui'
import { unique } from './helpers/unique'

test('下载数据后断网重开页面，恢复连接后隐藏旧信息提示', async ({ page, context }) => {
  test.skip(process.env.E2E_OFFLINE_PRODUCTION !== '1', '需要由后端托管的生产构建')
  test.setTimeout(180_000)
  const title = unique('offline-todo')
  const timeTag = unique('offline-window')
  const includedTimeDescription = `Read #${timeTag}`
  const excludedTimeDescription = unique('offline-time-window')
  let timeRecordIds: number[] = []
  await loginAndOpen(page, '/app/tasks?view=all')
  const me = await page.request.get('/api/v1/auth/me')
  const user = (await me.json()).user as { sync_settings: unknown; default_tzid: string }
  const originalSettings = user.sync_settings
  async function cleanup(): Promise<void> {
    await context.setOffline(false)
    const results = await Promise.allSettled([
      (async () => {
        await deleteTasksMatching(page, title)
        const check = await apiFetch(
          page,
          'GET',
          `/api/v1/tasks?view=all&q=${encodeURIComponent(title)}`,
        )
        if (!check.ok()) throw new Error(`检查测试数据失败：HTTP ${check.status()}`)
        const result = (await check.json()) as { items: Array<{ summary: string | null }> }
        if (result.items.some((item) => item.summary === title)) throw new Error('测试待办清理失败')
      })(),
      (async () => {
        for (const id of timeRecordIds) {
          const deleted = await apiFetch(page, 'DELETE', `/api/v1/time-records/${id}`)
          if (!deleted.ok()) throw new Error(`清理测试时间记录失败：HTTP ${deleted.status()}`)
        }
      })(),
      apiFetch(page, 'PATCH', '/api/v1/me', { data: { sync_settings: originalSettings } }),
    ])
    const [deleted, timeRecord, settings] = results
    if (deleted.status === 'rejected') throw deleted.reason
    if (timeRecord.status === 'rejected') throw timeRecord.reason
    if (settings.status === 'rejected') throw settings.reason
    expect(settings.value.ok(), `恢复同步设置失败：HTTP ${settings.value.status()}`).toBe(true)
  }
  let testError: unknown
  let cleanupError: unknown
  try {
    await openNewItem(page, '任务')
    await page.locator('#task-title').fill(title)
    await page.getByRole('button', { name: '保存' }).click()
    await closeCreatedDetail(page, '待办详情')
    await expect(page.getByRole('listitem').filter({ hasText: title })).toBeVisible()
    async function createTimeRecord(
      description: string,
      startedAt: Date,
      endedAt: Date,
    ): Promise<number> {
      const response = await apiFetch(page, 'POST', '/api/v1/time-records', {
        data: {
          description,
          started_at: startedAt.toISOString(),
          ended_at: endedAt.toISOString(),
        },
      })
      expect(response.ok(), `创建测试时间记录失败：HTTP ${response.status()}`).toBe(true)
      const id = ((await response.json()) as { id: number }).id
      timeRecordIds = [...timeRecordIds, id]
      return id
    }
    const now = new Date(await page.evaluate(() => Date.now()))
    // 固定在账号时区的当日中午，避免凌晨跨日和运行机器时区影响离线窗口。
    const timeParts = new Intl.DateTimeFormat('en-GB', {
      timeZone: user.default_tzid,
      hour: '2-digit',
      minute: '2-digit',
      hourCycle: 'h23',
    }).formatToParts(now)
    const hour = Number(timeParts.find((part) => part.type === 'hour')?.value)
    const minute = Number(timeParts.find((part) => part.type === 'minute')?.value)
    const includedStart = new Date(now.getTime() + (12 * 60 - hour * 60 - minute) * 60_000)
    const includedTimeRecordId = await createTimeRecord(
      includedTimeDescription,
      includedStart,
      new Date(includedStart.getTime() + 15 * 60_000),
    )
    const excludedStart = new Date(now.getTime() - 49 * 60 * 60 * 1000)
    const excludedTimeRecordId = await createTimeRecord(
      excludedTimeDescription,
      excludedStart,
      new Date(excludedStart.getTime() + 30 * 60 * 1000),
    )

    const settingsPageErrors: string[] = []
    page.on('pageerror', (error) => settingsPageErrors.push(error.message))
    page.on('response', (response) => {
      if (response.request().resourceType() === 'script' && response.status() >= 400) {
        settingsPageErrors.push(`脚本 HTTP ${response.status()}：${response.url()}`)
      }
    })
    await page.goto('/app/settings/sync')
    await expect(page).toHaveURL(/\/app\/settings\/sync(?:[?#]|$)/)
    const headings = await page.locator('h1, h2, h3').allTextContents()
    const pageState = `标题：${JSON.stringify(headings)}；错误：${JSON.stringify(settingsPageErrors)}`
    await expect(page.getByRole('heading', { name: '离线访问' }), pageState).toBeVisible()
    await expect(page.locator('#sync-page-cache')).toHaveCount(0)
    const dataCache = page.locator('#sync-data-cache')
    await expect(dataCache).toHaveAttribute('role', 'checkbox')
    await expect(dataCache).toHaveAttribute('aria-label', '启用离线访问')
    if (!(await dataCache.isChecked())) await dataCache.check()
    const timeRecordBefore = page.locator('#sync-time_records-before')
    const timeRecordAfter = page.locator('#sync-time_records-after')
    await expect(timeRecordBefore).toHaveValue('3')
    await expect(timeRecordAfter).toHaveValue('5')
    await timeRecordBefore.fill('0')
    await timeRecordAfter.fill('0')
    await page.getByRole('button', { name: '保存设置' }).click()
    await expect(page.getByText('同步设置已保存')).toBeVisible({ timeout: 60_000 })
    // 等待快照提交完成后再切断网络，避免把下载中断当作离线读取失败。
    await expect
      .poll(
        async () =>
          page.evaluate(
            async ({ expectedTitle, includedTimeRecordId, excludedTimeRecordId }) => {
              const id = localStorage.getItem('meridian.offline.active-user')
              if (!id) return false
              const db = await new Promise<IDBDatabase>((resolve, reject) => {
                const request = indexedDB.open('meridian-offline')
                request.onsuccess = () => resolve(request.result)
                request.onerror = () => reject(request.error)
              })
              try {
                return await new Promise<boolean>((resolve, reject) => {
                  const request = db
                    .transaction('snapshots')
                    .objectStore('snapshots')
                    .get(Number(id))
                  request.onsuccess = () => {
                    const snapshot = request.result as
                      | {
                          tasks?: Array<{ summary?: string }>
                          timeRecords?: Array<{ id?: number }>
                        }
                      | undefined
                    if (!snapshot) {
                      resolve(false)
                      return
                    }
                    resolve(
                      Boolean(
                        snapshot.tasks?.some((task) => task.summary === expectedTitle) &&
                        snapshot.timeRecords?.some(
                          (record) => record.id === includedTimeRecordId,
                        ) &&
                        !snapshot.timeRecords?.some((record) => record.id === excludedTimeRecordId),
                      ),
                    )
                  }
                  request.onerror = () => reject(request.error)
                })
              } finally {
                db.close()
              }
            },
            { expectedTitle: title, includedTimeRecordId, excludedTimeRecordId },
          ),
        { timeout: 60_000 },
      )
      .toBe(true)

    // 数据快照与页面缓存独立完成；断网前还需确认 SW 接管并缓存入口。
    await expect
      .poll(
        () =>
          page.evaluate(async () => {
            if (!navigator.serviceWorker.controller?.scriptURL.endsWith('/meridian-sw.js')) {
              return false
            }
            const keys = await caches.keys()
            for (const key of keys.filter((name) => name.startsWith('meridian-pages-'))) {
              if (await (await caches.open(key)).match('/app/')) return true
            }
            return false
          }),
        { timeout: 60_000 },
      )
      .toBe(true)
    // 观察发送和重连阶段，防止按钮禁用后快捷键仍排队写回。
    const writes: string[] = []
    page.on('request', (request) => {
      if (
        request.url().includes('/api/v1/') &&
        ['POST', 'PUT', 'PATCH', 'DELETE'].includes(request.method())
      )
        writes.push(request.method())
    })
    await context.setOffline(true)
    await page.goto('/app/tasks?view=all')
    await expect(page.getByRole('listitem').filter({ hasText: title })).toBeVisible()
    await expect(page.getByRole('status').filter({ hasText: '仅显示已下载范围' })).toBeVisible()
    await expect(page.getByTestId('offline-banner')).toBeVisible()
    const row = page.getByRole('listitem').filter({ hasText: title })
    await expect(row.getByRole('checkbox', { name: '标为完成' })).toBeDisabled()
    await expect(page.getByRole('button', { name: '新建', exact: true }).first()).toBeDisabled()
    await page.keyboard.press('c')
    await expect(page.getByRole('dialog')).toHaveCount(0)
    await page.getByRole('button', { name: '同步状态和操作' }).click()
    await expect(page.getByTestId('sync-stale-hint')).toContainText('正在显示旧信息')
    await page.goto('/app/time?tab=report')
    await expect(page.getByRole('heading', { name: '按标签' })).toBeVisible()
    await expect(page.getByText(`#${timeTag}`, { exact: true })).toBeVisible()
    expect(writes).toEqual([])
    await context.setOffline(false)
    await page.getByRole('button', { name: '同步状态和操作' }).click()
    await expect(page.getByTestId('sync-stale-hint')).toBeHidden({ timeout: 30_000 })
    await expect(page.getByTestId('offline-banner')).toBeHidden()
    expect(writes).toEqual([])
    await page.goto('/app/settings/sync')
    await page.getByRole('button', { name: '清空本地数据' }).click()
    await expect(page.getByText('本地数据已清空')).toBeVisible()
    const snapshotCount = await page.evaluate(
      () =>
        new Promise<number>((resolve, reject) => {
          const open = indexedDB.open('meridian-offline')
          open.onerror = () => reject(open.error)
          open.onsuccess = () => {
            const db = open.result
            const request = db.transaction('snapshots').objectStore('snapshots').count()
            request.onsuccess = () => {
              db.close()
              resolve(request.result)
            }
            request.onerror = () => {
              db.close()
              reject(request.error)
            }
          }
        }),
    )
    expect(snapshotCount).toBe(0)
    await page.getByRole('button', { name: '清空页面缓存' }).click()
    await expect(page.getByText('页面缓存已清空')).toBeVisible()
    const pageCacheCount = await page.evaluate(async () => {
      const registrations = await navigator.serviceWorker.getRegistrations()
      const caches = await window.caches.keys()
      return (
        registrations.filter(
          (item) =>
            item.active?.scriptURL.endsWith('/meridian-sw.js') ||
            item.installing?.scriptURL.endsWith('/meridian-sw.js') ||
            item.waiting?.scriptURL.endsWith('/meridian-sw.js'),
        ).length + caches.filter((key) => key.startsWith('meridian-pages-')).length
      )
    })
    expect(pageCacheCount).toBe(0)
  } catch (error) {
    testError = error
    throw error
  } finally {
    try {
      await cleanup()
    } catch (error) {
      cleanupError = error
      if (testError) console.error('离线测试清理失败：', error)
    }
  }
  if (cleanupError) throw cleanupError
})
