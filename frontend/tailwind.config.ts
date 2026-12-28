import type { Config } from "tailwindcss";

export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#17211d",
        cedar: "#0f3d37",
        gold: "#c79a3b",
        mist: "#eef5f2",
        clay: "#b95c3b",
        surface: "rgb(var(--c-surface) / <alpha-value>)",
        card: "rgb(var(--c-card) / <alpha-value>)",
        line: "rgb(var(--c-line) / <alpha-value>)",
        muted: "rgb(var(--c-muted) / <alpha-value>)",
        heading: "rgb(var(--c-heading) / <alpha-value>)",
        accent: "rgb(var(--c-accent) / <alpha-value>)",
        "accent-soft": "rgb(var(--c-accent-soft) / <alpha-value>)"
      },
      boxShadow: {
        soft: "0 18px 55px rgba(15, 61, 55, 0.14)",
        card: "0 1px 2px rgba(15, 61, 55, 0.06), 0 8px 24px rgba(15, 61, 55, 0.08)"
      }
    }
  },
  plugins: []
} satisfies Config;
