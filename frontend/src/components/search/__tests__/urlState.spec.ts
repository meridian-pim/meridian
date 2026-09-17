import { describe, expect, it } from 'vitest'

import {
  SEARCH_KINDS,
  isFirstPartySearchKind,
  isPluginSearchKind,
  isSearchKind,
  parseSearchQuery,
  serializeSearchQuery,
} from '@/components/search/urlState'

describe('search urlState kinds', () => {
  it('keeps the four first-party kinds', () => {
    expect(SEARCH_KINDS).toEqual(['event', 'task', 'contact', 'time_record'])
  })

  it('parses first-party kinds and ignores unknown first-party names', () => {
    const parsed = parseSearchQuery({ kind: ['event', 'journal', 'note', 'task'] })
    expect(parsed.kinds).toEqual(['event', 'task'])
    expect(parsed.kinds.every(isFirstPartySearchKind)).toBe(true)
  })

  it('parses plugin_<id>_ kinds from the URL', () => {
    const parsed = parseSearchQuery({
      kind: ['plugin_probe_ping', 'plugin_example_tick', 'plugin_probe_ping'],
    })
    expect(parsed.kinds).toEqual(['plugin_probe_ping', 'plugin_example_tick'])
    expect(parsed.kinds.every(isPluginSearchKind)).toBe(true)
  })

  it('drops malformed plugin kinds and mixed junk', () => {
    const parsed = parseSearchQuery({
      kind: ['plugin_', 'plugin_probe', 'plugin_probe_', 'Plugin_probe_ping', 'eventx'],
    })
    expect(parsed.kinds).toEqual([])
    expect(isSearchKind('plugin_probe_ping')).toBe(true)
    expect(isSearchKind('journal')).toBe(false)
    expect(isSearchKind('event')).toBe(true)
  })

  it('serializes plugin kinds even when all first-party kinds are selected', () => {
    const allFirstParty = [...SEARCH_KINDS]
    expect(serializeSearchQuery(parseSearchQuery({}))).toEqual({})
    expect(serializeSearchQuery({ ...parseSearchQuery({}), kinds: allFirstParty })).toEqual({})
    expect(
      serializeSearchQuery({
        ...parseSearchQuery({}),
        kinds: [...allFirstParty, 'plugin_probe_ping'],
      }),
    ).toEqual({
      kind: [...allFirstParty, 'plugin_probe_ping'],
    })
    expect(serializeSearchQuery(parseSearchQuery({ kind: 'plugin_probe_ping' }))).toEqual({
      kind: ['plugin_probe_ping'],
    })
  })
})
