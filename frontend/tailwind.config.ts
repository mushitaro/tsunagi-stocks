import type { Config } from "tailwindcss";

// Fixed z-index scale (baseline-ui: NEVER use arbitrary z-*)
const zIndex = {
  base: "0",
  dropdown: "10",
  sticky: "20",
  banner: "30",
  modal: "40",
  popover: "50",
  toast: "60",
};

export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        // Distinctive typography (frontend-design): Geist for UI, Instrument Serif
        // for editorial accents, Geist Mono for tabular numbers.
        sans: ['"Geist"', "system-ui", "-apple-system", "Segoe UI", "sans-serif"],
        serif: ['"Instrument Serif"', "ui-serif", "Georgia", "serif"],
        mono: ['"Geist Mono"', "ui-monospace", "Menlo", "monospace"],
      },
      colors: {
        // Refined trading-terminal palette: deep ink + single teal accent.
        bg: {
          DEFAULT: "#08111e",
          elev: "#0e1a2c",
          card: "#11233b",
          line: "#1c2c46",
        },
        accent: {
          DEFAULT: "#5eead4",
          warn: "#fbbf24",
          danger: "#f87171",
        },
      },
      letterSpacing: {
        tight: "-0.01em",
        tighter: "-0.02em",
      },
      zIndex,
      spacing: {
        "safe-top": "env(safe-area-inset-top)",
        "safe-bottom": "env(safe-area-inset-bottom)",
      },
    },
  },
  plugins: [],
} satisfies Config;
