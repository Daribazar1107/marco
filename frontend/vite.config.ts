import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// During development (npm run dev) the page runs on :5173 and every API call
// goes to FastAPI on :8000. After "npm run build", FastAPI serves frontend/dist itself.
const backend = "http://localhost:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": backend,
      "/tts": backend,
      "/static": backend,
    },
  },
});
