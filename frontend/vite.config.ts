import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'

const API_PROXY_PREFIX = '/api'

export default defineConfig(({ mode }) => {
  // loadEnv also includes VITE_* variables supplied by the process
  // environment, which is how Docker Compose configures the proxy target.
  const env = loadEnv(mode, '.', 'VITE_')
  // Inside Docker the web container reaches FastAPI by its Compose service
  // name. On the host, localhost is correct because the backend port is
  // published. The browser only ever talks to this dev/preview server.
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
