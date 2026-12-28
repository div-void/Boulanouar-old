import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  test: {
    environment: "jsdom",
    globals: true,
    // The suite exercises full user flows through React Testing Library.
    // The default 5s budget is too tight on slower CI machines and causes
    // flaky timeouts even when the assertions themselves pass.
    testTimeout: 20000,
    hookTimeout: 20000,
  },
});
