import { fileURLToPath, URL } from 'node:url'

import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  plugins: [vue()],

  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },

  test: {
    environment: 'jsdom',
    globals: true,
    include: ['src/**/*.{test,spec}.ts', 'src/**/__tests__/**/*.{test,spec}.ts'],
    // e2e/ 归 Playwright 管，别让 Vitest 也去跑
    exclude: ['node_modules/**', 'dist/**', 'e2e/**'],
    setupFiles: ['./src/test/setup.ts'],
    // 视图级用例要挂载 router + pinia + vue-query，本机干净时约 2s。默认 5s 在
    // CI 这种多 worker 抢 CPU 的机器上会偶发超时——不是断言失败，是没跑完。
    testTimeout: 20_000,
    hookTimeout: 20_000,
    coverage: {
      provider: 'v8',
      reporter: ['text', 'json-summary'],
      // 生成物与纯类型文件不计入覆盖率
      exclude: [
        'src/components/ui/**',
        'src/api/generated/**',
        'src/**/*.d.ts',
        'src/main.ts',
        'e2e/**',
      ],
    },
  },
})
