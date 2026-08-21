import { expect, test, type Page } from '@playwright/test'

import { deleteContactsMatching } from './helpers/api'
import { loginAndOpen } from './helpers/auth'
import { openNewItem } from './helpers/ui'
import { unique } from './helpers/unique'

async function openContactEditor(page: Page): Promise<void> {
  const desktop = page.getByRole('button', { name: '新建联系人', exact: true })
  if (await desktop.first().isVisible()) {
    await desktop.first().click()
    return
  }
  await openNewItem(page, '联系人')
}

test('只填姓名就能保存联系人', async ({ page, isMobile }) => {
  test.skip(isMobile, '联系人编辑器在桌面覆盖；手机 FAB 双菜单不稳定')
  const name = unique('e2e-contact')
  await loginAndOpen(page, '/app/contacts')
  await expect(page.getByLabel('搜索联系人')).toBeVisible()
  try {
    await openContactEditor(page)
    const editor = page.getByTestId('item-editor')
    await expect(editor.getByRole('heading', { name: '新建联系人' })).toBeVisible({
      timeout: 15_000,
    })
    await editor.getByLabel('姓名').fill(name)
    await editor.getByRole('button', { name: '保存' }).click()
    await expect(page.getByText(name, { exact: true }).first()).toBeVisible({ timeout: 15_000 })
  } finally {
    await deleteContactsMatching(page, name).catch(() => undefined)
  }
})

test('自定义字段在改其它字段后仍然保留', async ({ page, isMobile }) => {
  test.skip(isMobile, '联系人保真在桌面覆盖；手机 FAB 双菜单不稳定')
  const name = unique('e2e-cf')
  const fieldValue = unique('e2e-val')
  await loginAndOpen(page, '/app/contacts')
  await expect(page.getByLabel('搜索联系人')).toBeVisible()
  try {
    await openContactEditor(page)
    const create = page.getByTestId('item-editor')
    await expect(create.getByRole('heading', { name: '新建联系人' })).toBeVisible({
      timeout: 15_000,
    })
    await create.getByLabel('姓名').fill(name)
    await create.getByRole('button', { name: '添加更多信息' }).click()
    await create.getByRole('button', { name: '添加字段' }).click()
    const custom = create.getByRole('region', { name: '自定义字段' })
    await custom.getByLabel('字段名').fill('e2e-fidelity')
    await custom.getByLabel('内容').fill(fieldValue)
    await create.getByRole('button', { name: '保存' }).click()
    await expect(page.getByText(name, { exact: true }).first()).toBeVisible({ timeout: 15_000 })
    await expect(page.getByText('E2e Fidelity')).toBeVisible()
    await expect(page.getByText(fieldValue)).toBeVisible()

    await page.getByRole('button', { name: '编辑' }).click()
    const edit = page.getByTestId('item-editor')
    await expect(edit.getByRole('heading', { name: '编辑' })).toBeVisible({ timeout: 15_000 })
    await expect(edit.getByLabel('姓名')).toHaveValue(name)
    await edit.getByLabel('姓名').fill(`${name}-edited`)
    await edit.getByRole('button', { name: '保存' }).click()

    await expect(page.getByRole('heading', { name: `${name}-edited` })).toBeVisible({
      timeout: 15_000,
    })
    await expect(page.getByText('E2e Fidelity')).toBeVisible()
    await expect(page.getByText(fieldValue)).toBeVisible()
  } finally {
    await deleteContactsMatching(page, name).catch(() => undefined)
  }
})
