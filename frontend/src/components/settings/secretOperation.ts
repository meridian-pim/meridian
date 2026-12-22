import { shallowRef } from 'vue'

// 同一页面的凭据面板共用互斥，避免一次性明文被另一操作覆盖或遮挡。
export const activeSecretOperation = shallowRef<symbol | null>(null)
