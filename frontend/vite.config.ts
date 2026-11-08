import vue from '@vitejs/plugin-vue'
import tailwindcss from '@tailwindcss/vite'
import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vite'
import vueDevTools from 'vite-plugin-vue-devtools'

import { vditorAssetsPlugin } from './vite-vditor-assets'
import { offlinePagePlugin } from './vite-offline'

// 后端在开发时跑在 8000。这里代理让前端可以直接用同源路径，
// 与生产（前端产物由后端提供）行为一致。
const BACKEND = process.env.MERIDIAN_BACKEND ?? 'http://localhost:8000'

export default defineConfig({
  plugins: [vue(), vueDevTools(), tailwindcss(), vditorAssetsPlugin(), offlinePagePlugin()],

  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },

  server: {
    port: 5173,
    proxy: {
      '/api': { target: BACKEND, changeOrigin: true, timeout: 0 },
      '/dav': { target: BACKEND, changeOrigin: true },
      '/compat': { target: BACKEND, changeOrigin: true },
      '/mcp': { target: BACKEND, changeOrigin: true },
      '/health': { target: BACKEND, changeOrigin: true },
      '/ready': { target: BACKEND, changeOrigin: true },
      '/version': { target: BACKEND, changeOrigin: true },
    },
  },

  build: {
    // 直接构建进后端包内，生产由 FastAPI 提供静态文件，不需要单独的前端服务。
    // Dockerfile 的前端阶段用 --outDir dist 覆盖此路径。
    outDir: fileURLToPath(new URL('../src/meridian/web/dist', import.meta.url)),
    emptyOutDir: true,
    sourcemap: false,
    // 分包完全依赖路由级懒加载（router/*.routes.ts 里的动态 import）。
    // 手写 manualChunks 反而会把共享的 vue/router/pinia 拽进某个布局的包里。
  },
})
