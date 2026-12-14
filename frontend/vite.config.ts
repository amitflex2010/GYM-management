import react from "@vitejs/plugin-react";
import { loadEnv } from "vite";
import { defineConfig } from "vitest/config";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, ".", "");
  const apiTarget = env.API_PROXY_TARGET || "http://localhost:8010";

  return {
    plugins: [react()],
    server: {
      host: true,
      port: 5173,
      // Same origin in the browser, so the backend needs no CORS configuration.
      proxy: {
        "/api": { target: apiTarget, changeOrigin: false },
        "/health": { target: apiTarget, changeOrigin: false },
        "/mcp": { target: apiTarget, changeOrigin: false },
      },
      watch: { usePolling: env.VITE_USE_POLLING === "true" },
    },
    test: { environment: "jsdom" },
  };
});
