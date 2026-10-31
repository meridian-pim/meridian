import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

/**
 * Token 对比度守门。算式与 docs/11 §12.4：正文 ≥ 4.5:1。
 * 改 main.css 的 --color-* 时跑这个，避免 muted/status 再掉到线以下。
 */

function oklchToLinear(L: number, C: number, H: number): [number, number, number] {
  const hr = (H * Math.PI) / 180
  const a = C * Math.cos(hr)
  const b = C * Math.sin(hr)
  const l_ = L + 0.3963377774 * a + 0.2158037573 * b
  const m_ = L - 0.1055613458 * a - 0.0638541728 * b
  const s_ = L - 0.0894841775 * a - 1.2914855480 * b
  const l = l_ ** 3
  const m = m_ ** 3
  const s = s_ ** 3
  return [
    4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
    -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
    -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s,
  ]
}

function linearToSrgb(c: number): number {
  const x = Math.min(1, Math.max(0, c))
  return x <= 0.0031308 ? 12.92 * x : 1.055 * x ** (1 / 2.4) - 0.055
}

function relLum(L: number, C: number, H: number): number {
  const lin = oklchToLinear(L, C, H)
  const r = linearToSrgb(lin[0])
  const g = linearToSrgb(lin[1])
  const b = linearToSrgb(lin[2])
  const f = (u: number) => (u <= 0.04045 ? u / 12.92 : ((u + 0.055) / 1.055) ** 2.4)
  return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)
}

function contrast(fg: [number, number, number], bg: [number, number, number]): number {
  const L1 = relLum(...fg)
  const L2 = relLum(...bg)
  const [hi, lo] = L1 > L2 ? [L1, L2] : [L2, L1]
  return (hi + 0.05) / (lo + 0.05)
}

function parseOklch(value: string): [number, number, number] {
  const match = /oklch\(\s*([0-9.]+)%?\s+([0-9.]+)\s+([0-9.]+)/.exec(value)
  if (!match?.[1] || !match[2] || !match[3]) throw new Error(`bad oklch: ${value}`)
  const rawL = match[1]
  const L = rawL.includes('%') || Number.parseFloat(rawL) > 1 ? Number.parseFloat(rawL) / 100 : Number.parseFloat(rawL)
  return [L, Number.parseFloat(match[2]), Number.parseFloat(match[3])]
}

function parseBlock(css: string, startMarker: string, endMarker: string): Map<string, [number, number, number]> {
  const start = css.indexOf(startMarker)
  const end = css.indexOf(endMarker, start + startMarker.length)
  if (start < 0 || end < 0) throw new Error(`missing block ${startMarker}`)
  // nosemgrep: nodejs_scan.javascript-dos-rule-regex_dos
  const block = css.slice(start, end)
  const tokens = new Map<string, [number, number, number]>()
  const re = /--color-([a-z-]+):\s*(oklch\([^)]+\))/g
  let match = re.exec(block)
  while (match) {
    const name = match[1]
    const value = match[2]
    if (name && value) tokens.set(name, parseOklch(value))
    match = re.exec(block)
  }
  return tokens
}

const css = readFileSync(join(dirname(fileURLToPath(import.meta.url)), '../main.css'), 'utf8')
const light = parseBlock(css, '@theme {', '@layer theme')
const dark = parseBlock(css, '.dark {', '--shadow-raised:')

const TEXT = ['content', 'content-muted', 'brand', 'danger', 'success', 'warning', 'readonly'] as const
const BACKGROUNDS = ['surface', 'surface-sunken', 'surface-raised'] as const

describe('OKLCH token contrast', () => {
  it('light: body text tokens reach 4.5:1 on surface and sunken', () => {
    for (const fgName of TEXT) {
      const fg = light.get(fgName)
      expect(fg, fgName).toBeTruthy()
      for (const bgName of BACKGROUNDS) {
        const bg = light.get(bgName)
        expect(bg, bgName).toBeTruthy()
        expect(contrast(fg!, bg!), `${fgName} on ${bgName}`).toBeGreaterThanOrEqual(4.5)
      }
    }
  })

  it('dark: body text tokens reach 4.5:1 on surface and sunken', () => {
    for (const fgName of TEXT) {
      const fg = dark.get(fgName)
      expect(fg, fgName).toBeTruthy()
      for (const bgName of BACKGROUNDS) {
        const bg = dark.get(bgName)
        expect(bg, bgName).toBeTruthy()
        expect(contrast(fg!, bg!), `${fgName} on ${bgName}`).toBeGreaterThanOrEqual(4.5)
      }
    }
  })

  it('light: brand-contrast on brand reaches 4.5:1', () => {
    const brand = light.get('brand')
    const contrastColor = light.get('brand-contrast')
    expect(brand && contrastColor).toBeTruthy()
    expect(contrast(contrastColor!, brand!)).toBeGreaterThanOrEqual(4.5)
  })
})
