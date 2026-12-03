import type { Config } from "tailwindcss";

const v = (name: string) => `rgb(var(--${name}) / <alpha-value>)`;

export default {
  content: ["./src/**/*.{ts,tsx}"],
  darkMode: ["class", '[data-theme="dark"]'],
  theme: {
    extend: {
      colors: {
        bg: v("bg"), surface: v("surface"), raised: v("raised"), line: v("line"), ink: v("ink"), muted: v("muted"), faint: v("faint"),
        accent: { DEFAULT: v("accent"), soft: v("accent-soft"), ink: v("accent-ink"), strong: v("accent-strong"), fg: v("accent-fg") },
        ok: { DEFAULT: v("ok"), soft: v("ok-soft") }, warn: { DEFAULT: v("warn"), soft: v("warn-soft") },
        bad: { DEFAULT: v("bad"), soft: v("bad-soft") }, info: { DEFAULT: v("info"), soft: v("info-soft") },
      },
      fontFamily: { sans: ["Inter", "ui-sans-serif", "system-ui", "-apple-system", "Segoe UI", "Roboto", "Helvetica Neue", "Arial", "sans-serif"] },
      borderRadius: { xl: "14px", "2xl": "18px" },
      boxShadow: {
        card: "5px 5px 12px rgb(var(--sh-dark)), -5px -5px 12px rgb(var(--sh-light))",
        sm: "2px 2px 5px rgb(var(--sh-dark)), -2px -2px 5px rgb(var(--sh-light))",
        inset: "inset 2px 2px 5px rgb(var(--sh-dark)), inset -2px -2px 5px rgb(var(--sh-light))",
        pop: "0 16px 40px rgb(0 0 0 / 0.22)",
      },
      fontSize: { "2xs": ["11px", "14px"] },
    },
  },
  plugins: [],
} satisfies Config;
