import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Dev server proxies API + WebSocket to the FastAPI backend (default :8000).
// In Docker the api is available at http://api:8000.
export default defineConfig({
  plugins: [react()],
  server: {
    host: "0.0.0.0",
    port: 5173,
    // Allow the e2b preview proxy host (and any other) to reach the dev server.
    allowedHosts: true,
    proxy: {
      "/api": { target: process.env.VITE_API_TARGET || "http://localhost:8000", changeOrigin: true },
      "/ws": { target: process.env.VITE_API_TARGET || "ws://localhost:8000", ws: true, changeOrigin: true },
    },
  },
});
