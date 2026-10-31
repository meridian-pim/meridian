/** 本用例专用标题，避免和库里已有数据或上次失败残留撞车。 */
export function unique(prefix: string): string {
  // nosemgrep: nodejs_scan.javascript-crypto-rule-node_insecure_random_generator
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
}
