import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./lib/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#17211d",
        muted: "#66746e",
        line: "#dbe4df",
        brand: "#0f8f72",
        brandDark: "#0b6f61",
        wash: "#f6f8f7"
      },
      borderRadius: {
        ui: "8px"
      },
      boxShadow: {
        panel: "0 18px 50px rgba(31,48,42,0.09)"
      }
    }
  },
  plugins: []
};

export default config;
