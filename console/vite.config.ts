import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  // The page may only load files from its own address, so nothing goes inside the HTML or CSS.
  build: { assetsInlineLimit: 0 },
  // For `npm run dev`: start `sf console` too, and add its #key=... to the address.
  server: { proxy: { "/api": { target: "http://127.0.0.1:8700", changeOrigin: true } } },
});
