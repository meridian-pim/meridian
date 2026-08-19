/**
 * 把任意集合颜色转到当前主题的 OKLCH 可用带，色相不动。
 * 见 docs/11-ui-design.md 9.4。
 */

export type ColorScheme = 'light' | 'dark'

const LIGHT_L = { min: 0.45, max: 0.62 }
const DARK_L = { min: 0.62, max: 0.78 }
const LIGHT_C_MAX = 0.16
const DARK_C_MAX = 0.14

/** 无颜色时按 collection_id 取的 12 色相，保证同一集合永远同一色。 */
const FALLBACK_HUES = [250, 280, 20, 40, 60, 90, 140, 170, 200, 220, 310, 350] as const

export interface Oklch {
  l: number
  c: number
  h: number
}

export function clampEventColor(input: string, scheme: ColorScheme): string {
  const parsed = parseColor(input)
  if (!parsed) return fallbackEventColor('0', scheme)
  return formatOklch(clampOklch(parsed, scheme))
}

export function fallbackEventColor(calendarId: string, scheme: ColorScheme): string {
  const hue = FALLBACK_HUES[hashHue(calendarId)] ?? 250
  const band = scheme === 'dark' ? DARK_L : LIGHT_L
  const chroma = scheme === 'dark' ? Math.min(0.12, DARK_C_MAX) : Math.min(0.12, LIGHT_C_MAX)
  return formatOklch({ l: (band.min + band.max) / 2, c: chroma, h: hue })
}

export function clampOklch(color: Oklch, scheme: ColorScheme): Oklch {
  const band = scheme === 'dark' ? DARK_L : LIGHT_L
  const cMax = scheme === 'dark' ? DARK_C_MAX : LIGHT_C_MAX
  return {
    l: Math.min(band.max, Math.max(band.min, color.l)),
    c: Math.min(cMax, Math.max(0, color.c)),
    h: color.h,
  }
}

function formatOklch(color: Oklch): string {
  const h = ((color.h % 360) + 360) % 360
  return `oklch(${color.l.toFixed(4)} ${color.c.toFixed(4)} ${h.toFixed(2)})`
}

function hashHue(id: string): number {
  let hash = 0
  for (let i = 0; i < id.length; i += 1) {
    hash = (hash * 31 + id.charCodeAt(i)) >>> 0
  }
  return hash % FALLBACK_HUES.length
}

function parseColor(input: string): Oklch | null {
  const trimmed = input.trim()
  const oklch = parseOklch(trimmed)
  if (oklch) return oklch
  const rgb = parseHex(trimmed)
  if (!rgb) return null
  return srgbToOklch(rgb[0], rgb[1], rgb[2])
}

function parseOklch(input: string): Oklch | null {
  const match = /^oklch\(\s*([0-9.]+%?)\s+([0-9.]+)\s+([0-9.]+)(?:deg)?/i.exec(input)
  if (!match) return null
  const rawL = match[1]
  const rawC = match[2]
  const rawH = match[3]
  if (!rawL || !rawC || !rawH) return null
  const l = rawL.endsWith('%') ? Number.parseFloat(rawL) / 100 : Number.parseFloat(rawL)
  const c = Number.parseFloat(rawC)
  const h = Number.parseFloat(rawH)
  if (![l, c, h].every(Number.isFinite)) return null
  return { l, c, h }
}

function parseHex(input: string): [number, number, number] | null {
  const hex = input.startsWith('#') ? input.slice(1) : input
  if (!/^[0-9a-fA-F]{3,8}$/.test(hex)) return null
  if (hex.length === 3 || hex.length === 4) {
    const r = hex[0]
    const g = hex[1]
    const b = hex[2]
    if (!r || !g || !b) return null
    return [Number.parseInt(r + r, 16), Number.parseInt(g + g, 16), Number.parseInt(b + b, 16)]
  }
  if (hex.length === 6 || hex.length === 8) {
    return [
      Number.parseInt(hex.slice(0, 2), 16),
      Number.parseInt(hex.slice(2, 4), 16),
      Number.parseInt(hex.slice(4, 6), 16),
    ]
  }
  return null
}

function srgbChannelToLinear(channel: number): number {
  const s = channel / 255
  return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
}

/** sRGB 8-bit → OKLCH。公式来自 Björn Ottosson 的 OKLab。 */
export function srgbToOklch(r: number, g: number, b: number): Oklch {
  const lr = srgbChannelToLinear(r)
  const lg = srgbChannelToLinear(g)
  const lb = srgbChannelToLinear(b)

  const l_ = 0.4122214708 * lr + 0.5363325363 * lg + 0.0514459929 * lb
  const m_ = 0.2119034982 * lr + 0.6806995451 * lg + 0.1073969566 * lb
  const s_ = 0.0883024619 * lr + 0.2817188376 * lg + 0.6299787005 * lb

  const l = Math.cbrt(l_)
  const m = Math.cbrt(m_)
  const s = Math.cbrt(s_)

  const L = 0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s
  const a = 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s
  const b2 = 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s

  const c = Math.hypot(a, b2)
  const h = (Math.atan2(b2, a) * 180) / Math.PI
  return { l: L, c, h: h < 0 ? h + 360 : h }
}
