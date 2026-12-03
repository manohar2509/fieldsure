import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// The browser talks only to Vite. Set VOICE_URL=ws://localhost:8788 to use the explicit fake.
const core = process.env.CORE_URL ?? "http://localhost:8000";
const voice = process.env.VOICE_URL ?? core.replace(/^http/, "ws");

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/v1/voice": { target: voice, ws: true },
      "/v1": { target: core },
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["src/test/setup.ts"],
    restoreMocks: true,
    unstubGlobals: true,
  },
});
