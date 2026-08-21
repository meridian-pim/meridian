export interface ParsedQuickAdd {
  summary: string
  tags: string[]
}

/** 结构化标签由 SmartTextInput 选中时写入；未选中的 #/日期文本都保留在标题。 */
export function parseQuickAdd(raw: string): ParsedQuickAdd {
  return { summary: raw.trim(), tags: [] }
}
