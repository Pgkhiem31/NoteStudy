import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const backend = "http://127.0.0.1:8000";
// Keep the browser Host for FastAPI's same-origin check.
const proxy = { "^/(auth/config|mail|notes|documents|ingest|ask)(?:/|\\?|$)": { target: backend, changeOrigin: false } };

export default defineConfig({
  plugins: [react()],
  server: { host: "127.0.0.1", proxy },
  preview: { host: "127.0.0.1", proxy },
});
