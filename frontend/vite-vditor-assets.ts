import {
  copyFileSync,
  cpSync,
  createReadStream,
  existsSync,
  mkdirSync,
  readFileSync,
  readdirSync,
  statSync,
  writeFileSync,
} from 'node:fs'
import { extname, join, normalize, sep } from 'node:path'
import { fileURLToPath } from 'node:url'
import type { Plugin, ViteDevServer } from 'vite'

const MIME: Record<string, string> = {
  '.css': 'text/css; charset=utf-8',
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.map': 'application/json; charset=utf-8',
  '.md': 'text/markdown; charset=utf-8',
  '.png': 'image/png',
  '.svg': 'image/svg+xml',
  '.txt': 'text/plain; charset=utf-8',
  '.woff': 'font/woff',
  '.woff2': 'font/woff2',
  '.wasm': 'application/wasm',
}

const PREFIX = '/assets/vditor/'
const FRONTEND_ROOT = fileURLToPath(new URL('./', import.meta.url))
const LICENSE_ROOT = fileURLToPath(new URL('./vditor-licenses/', import.meta.url))
const NPM_LICENSE_OVERRIDES = fileURLToPath(new URL('./npm-license-overrides/', import.meta.url))
const repositoryNotices = fileURLToPath(new URL('../THIRD-PARTY-NOTICES.md', import.meta.url))
const NOTICES_FILE = existsSync(repositoryNotices)
  ? repositoryNotices
  : fileURLToPath(new URL('./THIRD-PARTY-NOTICES.md', import.meta.url))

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

function safeLicenseFile(rel: string): string | null {
  const posixRel = rel.replaceAll('\\', '/').replace(/^\/+/, '')
  if (!posixRel || posixRel.includes('..')) return null
  const resolved = normalize(join(LICENSE_ROOT, posixRel))
  const prefix = LICENSE_ROOT.endsWith(sep) ? LICENSE_ROOT : LICENSE_ROOT + sep
  if (!resolved.startsWith(prefix) || !existsSync(resolved)) return null
  const stat = statSync(resolved)
  return stat.isFile() ? resolved : null
}

function isLicenseDocument(name: string): boolean {
  return /^(license|licence|copying|notice)([-_.]|$)/i.test(name)
}

function copyNpmRuntimeLicenses(destination: string): void {
  const lockPath = join(FRONTEND_ROOT, 'package-lock.json')
  const lock = JSON.parse(readFileSync(lockPath, 'utf8')) as {
    packages?: Record<
      string,
      { name?: string; version?: string; license?: string; dev?: boolean; devOptional?: boolean; optional?: boolean }
    >
  }
  const packages = lock.packages ?? {}
  const records: Array<{
    name: string
    version: string
    license: string
    package_path: string
    license_files: string[]
  }> = []
  const licenseRoot = join(destination, 'npm')

  for (const [packagePath, metadata] of Object.entries(packages).sort(([a], [b]) => a.localeCompare(b))) {
    if (
      !packagePath.startsWith('node_modules/') ||
      metadata.dev ||
      metadata.devOptional ||
      metadata.optional
    ) {
      continue
    }

    const packageDir = join(FRONTEND_ROOT, packagePath)
    const packageFiles = existsSync(packageDir)
      ? readdirSync(packageDir).filter((name) => isLicenseDocument(name) && statSync(join(packageDir, name)).isFile())
      : []
    const version = metadata.version ?? 'unknown'
    const outputRel = packagePath.slice('node_modules/'.length)
    const outputDir = join(licenseRoot, outputRel)
    mkdirSync(outputDir, { recursive: true })
    const copiedFiles: string[] = []

    for (const file of packageFiles) {
      copyFileSync(join(packageDir, file), join(outputDir, file))
      copiedFiles.push(file)
    }

    const packageName = metadata.name ?? outputRel.split('/node_modules/').at(-1) ?? outputRel
    const overrideName = packageName.replaceAll('@', '+').replaceAll('/', '+')
    const override = join(NPM_LICENSE_OVERRIDES, `${overrideName}@${version}.txt`)
    if (copiedFiles.length === 0 && existsSync(override)) {
      copyFileSync(override, join(outputDir, 'LICENSE.txt'))
      copiedFiles.push('LICENSE.txt')
    }

    if (copiedFiles.length === 0) {
      throw new Error(`Missing license text for production frontend dependency ${packageName}@${version}`)
    }

    records.push({
      name: packageName,
      version,
      license: metadata.license ?? 'UNDECLARED',
      package_path: outputRel,
      license_files: copiedFiles,
    })
  }

  const manifest = join(destination, 'THIRD-PARTY-NOTICES.json')
  const notices = {
    format: 'meridian-third-party-notices/v1',
    generated_from: 'frontend/package-lock.json',
    packages: records,
  }
  writeFileSync(manifest, `${JSON.stringify(notices, null, 2)}\n`)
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
        const file =
          rel === 'THIRD-PARTY-NOTICES.md'
            ? existsSync(NOTICES_FILE)
              ? NOTICES_FILE
              : null
            : rel.startsWith('licenses/')
              ? safeLicenseFile(rel.slice('licenses/'.length))
              : safeFile(root, rel)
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
      const destination = join(outDir, 'assets', 'vditor')
      cpSync(join(root, 'dist'), join(destination, 'dist'), { recursive: true })
      cpSync(LICENSE_ROOT, join(destination, 'licenses'), { recursive: true })
      copyFileSync(NOTICES_FILE, join(destination, 'THIRD-PARTY-NOTICES.md'))
      copyNpmRuntimeLicenses(join(outDir, 'assets', 'third-party'))
    },
  }
}
