import { describe, expect, it } from 'vitest'

import {
  buildTagColorMap,
  findMergeTarget,
  lookupTagColor,
  normalizeTagName,
  rewriteEstimate,
  tagBadgeStyle,
  visibleTagColors,
} from '@/lib/tags'

describe('normalizeTagName', () => {
  it('strips, collapses whitespace to hyphens, and casefolds like the backend', () => {
    expect(normalizeTagName('  AMC 10 ')).toBe('amc-10')
    expect(normalizeTagName('Work')).toBe('work')
    expect(normalizeTagName('  Work\tTag  ')).toBe('work-tag')
    expect(normalizeTagName('Straße')).toBe('strasse')
    expect(normalizeTagName('STRASSE')).toBe('strasse')
  })
})

describe('findMergeTarget', () => {
  const catalog = [
    { name: 'work', display_name: 'Work', counts: { event: 2, task: 1, contact: 0 } },
    { name: 'amc-10', display_name: 'AMC 10', counts: { event: 4, task: 0, contact: 1 } },
    { name: 'strasse', display_name: 'Strasse', counts: { event: 1, task: 0, contact: 0 } },
  ]

  it('does not treat display-only casing or spacing as a merge', () => {
    expect(findMergeTarget(catalog, 'work', 'WORK')).toBeUndefined()
    expect(findMergeTarget(catalog, 'work', '  Work  ')).toBeUndefined()
    expect(findMergeTarget(catalog, 'amc-10', 'AMC 10')).toBeUndefined()
  })

  it('detects merges that naive === on name/display would miss', () => {
    expect(findMergeTarget(catalog, 'home', 'WORK')?.name).toBe('work')
    expect(findMergeTarget(catalog, 'home', '  amc-10  ')?.name).toBe('amc-10')
    expect(findMergeTarget(catalog, 'home', 'AMC-10')?.name).toBe('amc-10')
    expect(findMergeTarget(catalog, 'home', 'Straße')?.name).toBe('strasse')
    expect(rewriteEstimate(catalog[0]!, catalog[1]!)).toBe(8)
  })
})

describe('tag color map', () => {
  const map = buildTagColorMap([
    { name: 'Work', color: '#ff8800' },
    { name: 'home', color: null },
    { name: 'bad', color: 'red' },
    { name: 'short', color: '#fff' },
    { name: 'focus', color: '#112233' },
    { name: 'deep', color: '#445566' },
  ])

  it('maps a normalized name to hex and skips null/invalid', () => {
    expect(lookupTagColor(map, 'work')).toBe('#ff8800')
    expect(lookupTagColor(map, 'Work')).toBe('#ff8800')
    expect(lookupTagColor(map, 'home')).toBeUndefined()
    expect(lookupTagColor(map, 'bad')).toBeUndefined()
    expect(lookupTagColor(map, 'short')).toBeUndefined()
    expect(lookupTagColor(map, 'missing')).toBeUndefined()
  })

  it('keeps multiple colours and drops uncoloured names', () => {
    expect(visibleTagColors(['work', 'home', 'focus', 'deep', 'missing'], map)).toEqual([
      '#ff8800',
      '#112233',
      '#445566',
    ])
    expect(tagBadgeStyle(undefined)).toBeUndefined()
    expect(tagBadgeStyle('#ff8800')).toEqual({
      color: '#ff8800',
      backgroundColor: 'color-mix(in oklch, #ff8800 16%, transparent)',
    })
  })
})
