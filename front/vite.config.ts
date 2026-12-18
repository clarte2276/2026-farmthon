import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, "..", "");
  const apiHost = env.VITE_API_HOST === "localhost" || !env.VITE_API_HOST ? "127.0.0.1" : env.VITE_API_HOST;
  const apiPort = env.VITE_API_PORT || "8000";
  const target = `http://${apiHost}:${apiPort}`;
  const apiPrefix = env.VITE_API_PREFIX || "/api/v1";

  return {
    plugins: [react()],
    envDir: "..",
    server: {
      host: "127.0.0.1",
      port: 5173,
      proxy: {
        [apiPrefix]: {
          target,
          changeOrigin: true,
          rewrite: (path) => `/api/v1${path.slice(apiPrefix.length)}`,
        },
        "/health": {
          target,
          changeOrigin: true,
        },
      },
    },
  };
});
