import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: "./src/test/setup.ts",
    // Playwright runs the end-to-end tests against a running stack (ADR-015), never Vitest.
    include: ["src/**/*.test.{ts,tsx}"],
  },
});
