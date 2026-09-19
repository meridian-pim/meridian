export async function loadVditor() {
  const [{ default: Vditor }] = await Promise.all([
    import('vditor'),
    import('vditor/dist/index.css'),
  ])
  await import('@/styles/vditor-theme.css')
  return Vditor
}
