import { describe, expect, it } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { appRoutes } from '@/router/app.routes'

describe('settings routes', () => {
  it('legacy settings URL opens appearance by default', async () => {
    const router = createRouter({ history: createMemoryHistory(), routes: [appRoutes] })
    await router.push('/app/settings')
    await router.isReady()
    expect(router.currentRoute.value.name).toBe('app-settings-appearance')
  })

  it('keeps plugin list and plugin detail routes addressable', () => {
    const router = createRouter({ history: createMemoryHistory(), routes: [appRoutes] })
    expect(router.resolve('/app/settings/plugins').name).toBe('app-plugin-settings')
    expect(router.resolve('/app/settings/plugins/example').name).toBe(
      'app-plugin-settings-detail',
    )
  })
})
