/**
 * UI-06 隔离环境 vite 配置：复用根 vite.config.ts，仅把 /api 代理目标改为
 * 环境变量 `NAV_UI_BACKEND_URL`（默认 http://localhost:18000），避免打到共享
 * docker 栈的 qa-backend:8000。
 */
import { defineConfig, mergeConfig } from "vite";

import baseConfig from "../vite.config";

const backendUrl = process.env.NAV_UI_BACKEND_URL ?? "http://localhost:18000";

export default mergeConfig(
  baseConfig,
  defineConfig({
    server: {
      port: Number(process.env.NAV_UI_WEB_PORT ?? 5180),
      strictPort: true,
      proxy: {
        "/api": {
          target: backendUrl,
          changeOrigin: true,
        },
      },
    },
  }),
);
