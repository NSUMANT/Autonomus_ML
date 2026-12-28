import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'

const API_PROXY_PREFIX = '/api'

export default defineConfig(({ mode }) => {
  // This proxy is for the local Vite dev/preview server only. Vercel serves
  // static files, so production builds call the absolute VITE_API_BASE_URL.
  const env = loadEnv(mode, '.', 'VITE_')
  // Inside Compose, api:8000 is reachable on the private Compose network. On
  // the host, localhost is correct because port 8000 is bound to loopback.
  const proxyTarget = (env.VITE_API_PROXY_TARGET || 'http://localhost:8000').replace(/\/+$/, '')
  const proxy = {
    [API_PROXY_PREFIX]: {
      target: proxyTarget,
      changeOrigin: true,
      rewrite: (path: string) => path.replace(new RegExp(`^${API_PROXY_PREFIX}`), ''),
    },
  }

  return {
    plugins: [react()],
    server: {
      host: true,
      port: 5173,
      strictPort: true,
      proxy,
    },
    preview: {
      host: true,
      port: 5173,
      strictPort: true,
      proxy,
    },
  }
})
