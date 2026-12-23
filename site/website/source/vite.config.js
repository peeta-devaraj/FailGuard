import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { fileURLToPath } from 'node:url';

const placementWorker = process.env.FAILGUARD_PLACEMENT_WORKER;
const proxy = placementWorker ? { '/api/cube-placement': placementWorker } : undefined;

const entry = name => fileURLToPath(new URL(name, import.meta.url));

export default defineConfig({
  plugins: [react()],
  base: './',
  // The served site holds the static files. Nothing is copied back out of it.
  publicDir: entry('../dist'),
  build: {
    copyPublicDir: false,
    rollupOptions: { input: { lab: entry('./lab.html'), experiment: entry('./experiment.html') } },
  },
  server: { proxy },
  preview: { proxy },
});
