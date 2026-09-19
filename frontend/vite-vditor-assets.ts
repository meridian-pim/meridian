import { createReadStream, cpSync, existsSync, statSync } from 'node:fs'
import { extname, join, normalize, sep } from 'node:path'
import { fileURLToPath } from 'node:url'
import type { Plugin, ViteDevServer } from 'vite'

const MIME: Record<string, string> = {
  '.css': 'text/css; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.map': 'application/json; charset=utf-8',
  '.png': 'image/png',
  '.svg': 'image/svg+xml',
  '.woff': 'font/woff',
  '.woff2': 'font/woff2',
  '.wasm': 'application/wasm',
}

const PREFIX = '/assets/vditor/'

function vditorPackageRoot(): string {
  return fileURLToPath(new URL('./node_modules/vditor', import.meta.url))
}

function safeFile(root: string, rel: string): string | null {
  const posixRel = rel.replaceAll('\\', '/').replace(/^\/+/, '')
  if (posixRel !== 'dist' && !posixRel.startsWith('dist/')) return null
  const resolved = normalize(join(root, posixRel))
  const prefix = root.endsWith(sep) ? root : root + sep
  if (resolved !== root && !resolved.startsWith(prefix)) return null
  if (!existsSync(resolved)) return null
  const stat = statSync(resolved)
  if (!stat.isFile()) return null
  return resolved
}

/** 开发时托管 `node_modules/vditor/dist`，构建时拷到 outDir/assets/vditor/dist。 */
export function vditorAssetsPlugin(): Plugin {
  const root = vditorPackageRoot()
  let outDir = ''
  return {
    name: 'vditor-assets',
    configResolved(config) {
      outDir = config.build.outDir
    },
    configureServer(server: ViteDevServer) {
      server.middlewares.use((req, res, next) => {
        const url = req.url?.split('?')[0] ?? ''
        if (!url.startsWith(PREFIX)) {
          next()
          return
        }
        let rel = ''
        try {
          rel = decodeURIComponent(url.slice(PREFIX.length))
        } catch {
          res.statusCode = 400
          res.end()
          return
        }
        const file = safeFile(root, rel)
        if (!file) {
          res.statusCode = 404
          res.end()
          return
        }
        const type = MIME[extname(file).toLowerCase()] ?? 'application/octet-stream'
        res.setHeader('Content-Type', type)
        res.setHeader('Cache-Control', 'public, max-age=31536000, immutable')
        createReadStream(file).pipe(res)
      })
    },
    closeBundle() {
      if (!outDir || !existsSync(root)) return
      cpSync(join(root, 'dist'), join(outDir, 'assets', 'vditor', 'dist'), { recursive: true })
    },
  }
}
