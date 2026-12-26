import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const engine = "http://127.0.0.1:8787";

export default defineConfig({
  plugins: [react()],
  // On Vercel the same paths go to api/index.py (see vercel.json).
  server: { proxy: { "/find": engine, "/inspect": engine, "/open": engine, "/size": engine, "/health": engine } },
});
