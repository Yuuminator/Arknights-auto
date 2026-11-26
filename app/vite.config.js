import { defineConfig } from "vite";
import { svelte } from "@sveltejs/vite-plugin-svelte";

// The built app goes to server/web, where the Python server serves it (PC window, browser
// and phone all get the same page). `npm run dev` proxies the API to a running panel.
export default defineConfig({
  plugins: [svelte()],
  build: { outDir: "../server/web", emptyOutDir: true, chunkSizeWarningLimit: 900 },
  server: {
    port: 5173,
    proxy: {
      "/api": "http://127.0.0.1:8000",
      "/ws": { target: "ws://127.0.0.1:8000", ws: true },
    },
  },
});
