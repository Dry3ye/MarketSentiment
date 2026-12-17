/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        bull: "#16a34a",
        bear: "#dc2626",
        neutral: "#6b7280",
        panel: "#0f172a",
        panel2: "#111c33",
      },
    },
  },
  plugins: [],
};
