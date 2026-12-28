import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    host: '0.0.0.0',
    port: 3000,
    watch: { usePolling: true },
    proxy: {
      '/api/courses': {
        target: process.env.COURSES_SERVICE_URL || 'http://backend-courses:8001',
        changeOrigin: true,
      },
    },
  },
  // Unit tests: `npm test` (Vitest + React Testing Library, simulated browser = jsdom)
  test: {
    environment: 'jsdom',
    environmentOptions: {
      jsdom: { url: 'http://localhost:3000' },
    },
    globals: true,
    setupFiles: './src/setupTests.js',
    include: ['src/**/*.{test,spec}.{js,jsx,ts,tsx}'],
  },
})
