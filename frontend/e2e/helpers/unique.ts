import { randomBytes } from 'node:crypto'

/** 本用例专用标题，避免和库里已有数据或上次失败残留撞车。 */
export function unique(prefix: string): string {
  return `${prefix}-${Date.now()}-${randomBytes(3).toString('hex')}`
}
