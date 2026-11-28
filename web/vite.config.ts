/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  // No CORS: other pages on this machine must not read the API through the dev proxy.
  server: { cors: false, strictPort: true, proxy: { "/api": "http://127.0.0.1:8000" } },
  test: { environment: "node" },
});
