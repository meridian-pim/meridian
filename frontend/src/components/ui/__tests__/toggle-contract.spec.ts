import { readdirSync, readFileSync } from 'node:fs'
import { dirname, join, relative } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

/**
 * Reka 的 CheckboxRoot / SwitchRoot 只认 `modelValue` + `update:modelValue`，
 * 没有 `checked` 这个 prop，也从不发 `update:checked`。
 *
 * 写成 `:checked` / `@update:checked` 不会报错：Vue 把认不出的 prop 和监听器
 * 当 fallthrough attribute 透传到根元素，vue-tsc 也不管。结果是控件永远停在
 * 非受控状态——显示的勾选态和数据无关，点了也不会回调。曾经因此让待办勾选完成、
 * 全天开关、管理端 is_admin/is_active、布尔设置项集体失效，而单测因为手动
 * `$emit('update:checked')` 全都是绿的。
 */

const srcRoot = join(dirname(fileURLToPath(import.meta.url)), '../../..')

const files = readdirSync(srcRoot, { recursive: true, encoding: 'utf8' })
  .filter((entry) => entry.endsWith('.vue'))
  .map((entry) => join(srcRoot, entry))

/** 匹配 <Checkbox ...> / <Switch ...> 开标签（含自闭合）。 */
const TOGGLE_TAG = /<(Checkbox|Switch)\b[^>]*>/gs
const BAD_BINDING = /(?::checked|v-model:checked|@update:checked)\b/

describe('Reka toggle 绑定契约', () => {
  it('Checkbox / Switch 不使用 checked，只用 model-value', () => {
    const offenders: string[] = []

    for (const file of files) {
      const source = readFileSync(file, 'utf8')
      for (const match of source.matchAll(TOGGLE_TAG)) {
        if (!BAD_BINDING.test(match[0])) continue
        const line = source.slice(0, match.index).split('\n').length
        offenders.push(`${relative(srcRoot, file)}:${line} <${match[1]}>`)
      }
    }

    expect(offenders, `改用 :model-value / @update:model-value：\n${offenders.join('\n')}`).toEqual([])
  })

  it('全仓不出现 update:checked（Reka 没有这个事件）', () => {
    const offenders = files
      .filter((file) => readFileSync(file, 'utf8').includes('update:checked'))
      .map((file) => relative(srcRoot, file))

    expect(offenders).toEqual([])
  })
})
