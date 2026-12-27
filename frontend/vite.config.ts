import { sveltekit } from '@sveltejs/kit/vite';
import tailwindcss from '@tailwindcss/vite';
import adapter from '@sveltejs/adapter-static';
import { vitePreprocess } from '@sveltejs/vite-plugin-svelte';
import { defineConfig } from 'vitest/config';

export default defineConfig({
  // SvelteKit 3 takes its options here; svelte.config.js is gone.
  // https://svelte.dev/docs/kit/migrating-to-sveltekit-3
  plugins: [
    tailwindcss(),
    sveltekit({
      preprocess: vitePreprocess(),
      adapter: adapter({ fallback: 'index.html' }),
    }),
  ],
  server: {
    port: 5173,
    // The API compares the page's address with Host, so Host is passed on as it came.
    proxy: {
      '/api': { target: process.env.API_URL ?? 'http://api:8000', changeOrigin: false },
    },
  },
  test: { environment: 'node', include: ['src/**/*.test.ts'] },
});
