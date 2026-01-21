/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    "./templates/**/*.html",
    "./static/**/*.js",
    "./landingpage/**/*.py"
  ],
  theme: {
    extend: {
      colors: {
        primary: "#1A1A2E",
        accent: "#FF6B6B",
        secondary: "#4ECDC4",
        surface: "#F7F9FC",
        text: "#2D3748",
      },
      fontFamily: {
        sans: ["DM Sans", "sans-serif"],
        heading: ["Cabinet Grotesk", "DM Sans", "sans-serif"],
      },
      fontSize: {
        "9xl": ["8rem", { lineHeight: "1" }],
        "10xl": ["10rem", { lineHeight: "1" }],
      },
      spacing: {
        18: "4.5rem",
        88: "22rem",
        128: "32rem",
      },
      borderRadius: {
        "4xl": "2rem",
        "5xl": "2.5rem",
      },
      boxShadow: {
        accent: "0 0 30px rgba(255, 107, 107, 0.2)",
        primary: "0 0 30px rgba(26, 26, 46, 0.2)",
      },
      animation: {
        "fade-in-up": "fadeInUp 1s cubic-bezier(0.22, 1, 0.36, 1)",
        "pulse-slow": "pulse-slow 3s ease-in-out infinite",
      },
    },
  },
  plugins: [],
};
