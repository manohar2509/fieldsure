import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// In development the browser talks only to the Vite server. `/v1/voice` goes to the fake voice
// server (the real socket is not on main yet) and the rest of `/v1` goes to fieldsure-core.
const core = process.env.CORE_URL ?? "http://localhost:8000";
const voice = process.env.VOICE_URL ?? "ws://localhost:8788";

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
