import { expect, test } from '@playwright/test'

import { apiFetch, apiJson, createNonAdminUser, deleteAdminUser } from './helpers/api'
import { loginViaUi } from './helpers/auth'
import { unique } from './helpers/unique'

test('强制启用的目录插件仍需本人授权，撤权后无法再次同步', async ({ page, browser, baseURL }) => {
  test.skip(process.env.E2E_SDK_AGENDA !== '1', '仅在安装 agenda 示例的独立测试实例中运行')
  await loginViaUi(page)
  const admin = '/api/v1/admin/plugins/agenda/settings'
  const base = '/api/v1/plugins/agenda'
  const policyKeys = ['sdk_policy', 'sdk_audience']
  const original = await apiJson<{ items: { key: string; overridden: boolean }[] }>(
    page,
    'GET',
    admin,
  )
  expect(original.items.filter((v) => policyKeys.includes(v.key) && v.overridden)).toEqual([])

  const username = unique('sdk').replaceAll('-', '').slice(0, 32)
  const password = 'e2e-plugin-user'
  const user = await createNonAdminUser(page, username, password)
  const guest = await browser.newContext({ baseURL, locale: 'zh-CN', timezoneId: 'Asia/Shanghai' })
  try {
    await apiJson(page, 'PATCH', admin, {
      data: {
        items: [
          { key: 'sdk_audience', value: String(user.id) },
          { key: 'sdk_policy', value: '强制开启' },
        ],
      },
    })
    const client = await guest.newPage()
    await loginViaUi(client, username, password)
    const name = unique('SDK')
    await apiJson(client, 'POST', '/api/v1/calendars', { data: { name } })
    await client.goto('/app/settings/plugins/agenda')
    await expect(client.getByRole('switch', { name: '管理员已强制启用' })).toBeDisabled()
    const sync = client.getByRole('button', { name: /立即同步「日程导入示例」/ })
    const grant = client.getByRole('switch', { disabled: false })
    const save = client.getByRole('button', { name: '保存', exact: true })
    await expect(sync).toBeDisabled()
    await client.getByRole('button', { name: '选择', exact: true }).click()
    await client.getByText(name, { exact: true }).click()
    await grant.click()
    await save.click()
    await expect(sync).toBeEnabled()
    for (let i = 0; i < 2; i++) {
      const response = client.waitForResponse(
        (r) => r.url().endsWith(base + '/sync') && r.request().method() === 'POST',
      )
      await sync.click()
      expect((await (await response).json()).run_state.counts).toEqual({ processed: 1 })
    }
    await expect(grant).toBeChecked()
    await grant.click()
    await save.click()
    await expect(client.getByText(/请在下方确认个人授权/)).toBeVisible()
    await expect(sync).toBeDisabled()
    expect((await apiFetch(client, 'POST', base + '/sync')).status()).toBe(403)
  } finally {
    await guest.close()
    await apiJson(page, 'PATCH', admin, {
      data: { items: policyKeys.map((key) => ({ key, unset: true })) },
    })
    await deleteAdminUser(page, user.id)
  }
})
