/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        pri: "var(--pri)",
        acc: "var(--acc)",
        peach: "var(--peach)",
        trust: "var(--green)",
        mint: "var(--mint)",
        ink: "var(--ink)",
        muted: "var(--mut)",
        line: "var(--line)",
        canvas: "var(--canvas)",
        danger: "var(--rose)",
        dangerBg: "var(--rose-bg)",
      },
    },
  },
  plugins: [],
};
