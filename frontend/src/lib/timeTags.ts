const TAG_RE = /(?<!\S)#([^\s#]+)/g

export function tagsFromDescription(description: string): string[] {
  const seen = new Set<string>()
  const tags: string[] = []
  for (const match of description.matchAll(TAG_RE)) {
    const name = match[1]
    if (!name || seen.has(name)) continue
    seen.add(name)
    tags.push(name)
  }
  return tags
}
