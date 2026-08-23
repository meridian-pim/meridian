import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

import { describe, expect, it } from 'vitest'

const here = dirname(fileURLToPath(import.meta.url))
const todayView = readFileSync(join(here, '../../../views/widget/TodayView.vue'), 'utf8')
const menu = readFileSync(join(here, '../WidgetMenu.vue'), 'utf8')
const layout = readFileSync(join(here, '../../../layouts/WidgetLayout.vue'), 'utf8')
const css = readFileSync(join(here, '../../../styles/main.css'), 'utf8')

describe('widget container layout', () => {
  it('.widget-root 用 container-type，断点走容器查询而不是 md:', () => {
    expect(css).toContain('.widget-root')
    expect(css).toContain('container-type: size')
    expect(layout).toContain('widget-root')
    expect(todayView).toContain('@min-[480px]:grid-cols-2')
    expect(todayView).toContain('@min-[900px]:grid-cols-[minmax(11rem,0.8fr)_1.4fr_1fr]')
    expect(todayView).toContain('[&_h2]:hidden')
    expect(todayView).toContain('@min-[480px]:[&_h2]:block')
    expect(todayView).toContain('@min-[480px]:overflow-hidden')
    expect(todayView).not.toMatch(/\bmd:grid-cols/)
    expect(todayView).toContain("?? ['events', 'tasks']")
    expect(todayView).toContain("?? ['events', 'tasks', 'dates']")
    expect(todayView).toContain('text-2xl')
    expect(todayView).toContain('@min-[900px]:text-5xl')
    expect(menu).toContain('text-content-muted')
    expect(menu).toContain('hover:text-content')
    expect(menu).not.toMatch(/text-content-muted\/40/)
  })
})
