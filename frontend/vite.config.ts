import { defineConfig } from "vite";

export default defineConfig({
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8001",
        timeout: 180_000,
        proxyTimeout: 180_000,
      },
    },
  },
});
