import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

const archive = fileURLToPath(new URL('../analysis/experiments/shortgame-history-paired-20261121/', import.meta.url))
const queryQuotaArchive = fileURLToPath(new URL('../analysis/experiments/queryquota-v1/', import.meta.url))
const frontend = fileURLToPath(new URL('.', import.meta.url))
const cases = fileURLToPath(new URL('../contracts/context-eval/', import.meta.url))
const contextArchives = ['cards','support','support-bundles'].map(name => fileURLToPath(new URL('../analysis/experiments/context-v1-'+name+'/', import.meta.url)))

export default defineConfig({
  plugins: [vue()],
  server: {
    host: '127.0.0.1',
    fs: { allow: [frontend, archive, queryQuotaArchive, cases, ...contextArchives] },
    proxy: {
      '/context-api': { target: process.env.CONTEXT_WORKBENCH_URL || 'http://127.0.0.1:8091', changeOrigin: true },
      '/replay-assistant': { target: process.env.CONTROL_PLANE_URL || 'http://127.0.0.1:8080', changeOrigin: true },
      '/api': { target: process.env.CONTROL_PLANE_URL || 'http://127.0.0.1:8080', changeOrigin: true },
    },
  },
  build: { sourcemap: false },
})
