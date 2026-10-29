/** 启动前端独立演示，并提供仅监听本机的只读 mock API。 */

import { createServer as createHttpServer } from 'node:http'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

import { createServer as createViteServer } from 'vite'

const frontendRoot = dirname(fileURLToPath(import.meta.url))
const demoApiHost = '127.0.0.1'
const demoApiPort = Number(process.env.MERIDIAN_DEMO_API_PORT ?? 8002)
const demoApiUrl = `http://${demoApiHost}:${demoApiPort}`

const demoUser = {
  id: 1,
  username: 'demo',
  display_name: '演示用户',
  email: null,
  is_admin: false,
  default_tzid: 'Asia/Shanghai',
  week_start: 1,
  calendar_overlap_mode: 'overlay',
  time_reminder_lead_minutes: 10,
}

/** 为前端独立演示提供只读接口和空日历数据。 */
function createDemoApi() {
  return createHttpServer((request, response) => {
    const requestUrl = new URL(request.url ?? '/', demoApiUrl)
    response.setHeader('Cache-Control', 'no-store')

    if (request.method === 'GET' && requestUrl.pathname === '/health') {
      response.writeHead(200, { 'Content-Type': 'application/json' })
      response.end('{"status":"ok","demo":true}')
      return
    }

    if (request.method === 'GET' && requestUrl.pathname === '/api/v1/live') {
      response.writeHead(200, {
        'Content-Type': 'text/event-stream',
        'Cache-Control': 'no-cache',
        Connection: 'keep-alive',
      })
      response.write(': frontend-only demo connection\n\n')
      const heartbeat = setInterval(() => response.write(': heartbeat\n\n'), 15_000)
      request.on('close', () => clearInterval(heartbeat))
      return
    }

    if (request.method === 'GET' && requestUrl.pathname === '/api/v1/setup') {
      sendJson(response, 200, { needs_setup: false })
      return
    }

    if (request.method === 'GET' && requestUrl.pathname === '/api/v1/auth/me') {
      sendJson(response, 200, { user: demoUser, csrf_token: 'frontend-demo' })
      return
    }

    if (request.method === 'GET' && requestUrl.pathname === '/api/v1/time-records/running') {
      sendJson(response, 200, [])
      return
    }

    if (request.method === 'GET' && requestUrl.pathname.startsWith('/api/v1/')) {
      sendJson(response, 200, { items: [], next_cursor: null })
      return
    }

    sendJson(response, 405, { detail: '演示后端仅支持只读请求' })
  })
}

/** 以 JSON 格式返回演示接口数据。 */
function sendJson(response, status, body) {
  response.writeHead(status, { 'Content-Type': 'application/json' })
  response.end(JSON.stringify(body))
}

const demoApi = createDemoApi()
await new Promise((resolve, reject) => {
  demoApi.once('error', reject)
  demoApi.listen(demoApiPort, demoApiHost, resolve)
})

process.env.MERIDIAN_BACKEND = demoApiUrl

let vite
try {
  vite = await createViteServer({
    configFile: join(frontendRoot, 'vite.config.ts'),
    root: frontendRoot,
    server: {
      host: '127.0.0.1',
      port: Number(process.env.MERIDIAN_DEMO_VITE_PORT ?? 5173),
    },
  })
  await vite.listen()
} catch (error) {
  const closed = new Promise((resolve) => demoApi.close(resolve))
  demoApi.closeAllConnections()
  await closed
  throw error
}

console.log(`前端演示已启动：${vite.resolvedUrls?.local?.[0] ?? 'http://localhost:5173/'}`)
console.log(`只读 mock 后端：${demoApiUrl}`)
console.log('按 Ctrl+C 可同时停止前端和 mock 后端。')

let isClosing = false
async function closeDemo() {
  if (isClosing) return
  isClosing = true
  await vite.close()
  const closed = new Promise((resolve) => demoApi.close(resolve))
  demoApi.closeAllConnections()
  await closed
}

process.once('SIGINT', () => void closeDemo())
process.once('SIGTERM', () => void closeDemo())
