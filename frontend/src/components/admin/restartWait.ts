import { ref } from 'vue'

/**
 * After POST /admin/restart the process will drop. Any admin page that mounts
 * RestartWaitOverlay watches this flag and polls /health until it returns.
 */
export const restartWaiting = ref(false)

export function beginRestartWait(): void {
  restartWaiting.value = true
}

export function endRestartWait(): void {
  restartWaiting.value = false
}
