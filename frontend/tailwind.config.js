/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        serif: ['"Instrument Serif"', "Georgia", "serif"],
        sans: ['"Plus Jakarta Sans"', "system-ui", "sans-serif"],
        mono: ['"JetBrains Mono"', "ui-monospace", "monospace"],
      },
      colors: {
        canvas: "#F6F4EF",
        paper: "#FFFFFF",
        stone: "#EFECE4",
        ink: "#15181C",
        muted: "#575E68",
        rule: "#DFDAD0",
        navy: "#0F2942",
        brass: "#9A6B16",
        emeraldFin: "#0E6245",
        amberFin: "#9E5808",
        crimsonFin: "#A61B29",
      },
    },
  },
  plugins: [],
};
