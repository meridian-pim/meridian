import { describe, expect, it } from 'vitest'

import { queryKeys } from '@/api/queryKeys'
import { queryKeysForLiveKind } from '@/composables/useLiveInvalidation'

describe('queryKeysForLiveKind', () => {
  it('keeps first-party KEYS', () => {
    expect(queryKeysForLiveKind('events')).toEqual([queryKeys.events.all, ['event']])
    expect(queryKeysForLiveKind('tags')).toEqual([queryKeys.tags.all])
  })

  it('maps plugin_ prefix to plugin query keys instead of dropping', () => {
    expect(queryKeysForLiveKind('plugin_probe_tick')).toEqual([
      queryKeys.plugins.all,
      queryKeys.admin.plugins.all,
    ])
  })

  it('returns empty for unknown non-plugin kinds', () => {
    expect(queryKeysForLiveKind('unknown')).toEqual([])
  })
})
