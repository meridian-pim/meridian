import { toast } from 'vue-sonner'
import type { ExternalToast } from 'vue-sonner'

/** 瞬时错误 Toast 停留 5 秒（docs/11-ui-design.md 7.7）。 */
const DEFAULT_DURATION_MS = 5000
/** 可撤销删除：默认 15 秒，够点「撤销」。 */
const UNDO_DURATION_MS = 15000
const NETWORK_ERROR_TOAST_ID = 'api-network-error'

export function showNetworkErrorToast(message: string) {
  return toast.error(message, {
    id: NETWORK_ERROR_TOAST_ID,
    duration: DEFAULT_DURATION_MS,
    closeButton: true,
  })
}

export function useToast() {
  return {
    success(message: string, options?: ExternalToast) {
      return toast.success(message, { duration: DEFAULT_DURATION_MS, ...options })
    },
    error(message: string, options?: ExternalToast) {
      return toast.error(message, { duration: DEFAULT_DURATION_MS, ...options })
    },
    warning(message: string, options?: ExternalToast) {
      return toast.warning(message, { duration: DEFAULT_DURATION_MS, ...options })
    },
    info(message: string, options?: ExternalToast) {
      return toast.info(message, { duration: DEFAULT_DURATION_MS, ...options })
    },
    /** 412：不自动消失，带「重新载入」动作。 */
    conflict(message: string, action: { label: string; onClick: () => void }) {
      return toast.warning(message, {
        duration: Number.POSITIVE_INFINITY,
        closeButton: true,
        action,
      })
    },
    /**
     * 可撤销的删除（进回收站）不弹确认，直接删并给带「撤销」的 Toast（7.3 例外）。
     */
    undo(message: string, action: { label: string; onClick: () => void }, options?: ExternalToast) {
      return toast(message, {
        duration: UNDO_DURATION_MS,
        action,
        ...options,
      })
    },
  }
}
