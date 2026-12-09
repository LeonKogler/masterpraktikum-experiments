import { defineConfig } from "vite";

// `npm run dev` serves the app on :5173 and forwards the gateway's endpoints to it, so human
// results are saved and agent mode works while developing. `npm run build` writes dist/,
// which the gateway serves itself (python -m rapid3d.serve).
const GATEWAY = process.env.RAPID3D_GATEWAY ?? "http://127.0.0.1:8780";

export default defineConfig({
  server: {
    proxy: {
      "/api": GATEWAY,
      "/ws": { target: GATEWAY.replace(/^http/, "ws"), ws: true },
    },
  },
});
