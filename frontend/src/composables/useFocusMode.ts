import { ref, watch } from 'vue'

import { accountPreferenceKey, useAccountPreference } from '@/lib/accountPreferences'
import { expectedSessionUser } from '@/lib/sessionGuard'
import type { FocusDisplayMode } from '@/lib/focusTimerDisplay'

export const FOCUS_MODE_PREFS_KEY = 'meridian.focusMode'

export type FocusModePrefs = {
  showName: boolean
  showCalendar: boolean
  displayMode: FocusDisplayMode
}

const DEFAULT_PREFS: FocusModePrefs = {
  showName: true,
  showCalendar: true,
  displayMode: 'countdown',
}

function readPrefs(): FocusModePrefs {
  try {
    const raw = localStorage.getItem(accountPreferenceKey(FOCUS_MODE_PREFS_KEY))
    if (!raw) return { ...DEFAULT_PREFS }
    const parsed = JSON.parse(raw) as Partial<FocusModePrefs>
    return {
      showName: parsed.showName ?? DEFAULT_PREFS.showName,
      showCalendar: parsed.showCalendar ?? DEFAULT_PREFS.showCalendar,
      displayMode: parsed.displayMode === 'clock' ? 'clock' : 'countdown',
    }
  } catch {
    return { ...DEFAULT_PREFS }
  }
}

function writePrefs(prefs: FocusModePrefs): void {
  try {
    localStorage.setItem(accountPreferenceKey(FOCUS_MODE_PREFS_KEY), JSON.stringify(prefs))
  } catch {
    // ignore quota / private mode
  }
}

const open = ref(false)
const selectedRecordId = ref<number | null>(null)
const prefs = useAccountPreference(readPrefs)

watch(
  expectedSessionUser,
  () => {
    open.value = false
    selectedRecordId.value = null
  },
  { flush: 'sync' },
)

export function useFocusMode() {
  function openFocus(recordId?: number | null): void {
    if (recordId != null) selectedRecordId.value = recordId
    open.value = true
  }

  function closeFocus(): void {
    open.value = false
  }

  function setSelectedRecordId(id: number | null): void {
    selectedRecordId.value = id
  }

  function patchPrefs(patch: Partial<FocusModePrefs>): void {
    prefs.value = { ...prefs.value, ...patch }
    writePrefs(prefs.value)
  }

  return {
    open,
    selectedRecordId,
    prefs,
    openFocus,
    closeFocus,
    setSelectedRecordId,
    patchPrefs,
  }
}
