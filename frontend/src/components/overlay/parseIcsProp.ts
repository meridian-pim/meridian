import { unfoldCalendarText } from '@/components/history/diff'

function unescapeIcs(value: string): string {
  return value.replace(/\\([nN,;\\])/g, (_, ch: string) => {
    if (ch === 'n' || ch === 'N') return '\n'
    return ch
  })
}

/** 从 ICS 原文抽单个属性值（首个匹配；支持 `PROP;PARAM:value` 与行折叠）。 */
export function parseIcsProp(raw: string, name: string): string | null {
  const unfolded = unfoldCalendarText(raw)
  const want = name.toUpperCase()
  for (const line of unfolded.split('\n')) {
    if (!line) continue
    const colon = line.indexOf(':')
    if (colon <= 0) continue
    const prop = line.slice(0, colon).split(';')[0]!.toUpperCase()
    if (prop === want) return unescapeIcs(line.slice(colon + 1))
  }
  return null
}
