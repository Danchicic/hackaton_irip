import type { NextConfig } from "next";

/**
 * В браузере API всегда на том же origin: `/api` (docs/architecture.md).
 * - production и docker: `/api` и `/api/ws` проксирует Nginx (nginx/nginx.conf);
 * - `next dev` без Nginx: rewrites ниже отправляют `/api/*` на backend
 *   (`API_PROXY_TARGET`, по умолчанию http://localhost:8000). WebSocket через rewrites
 *   не проксируется — для живых событий запускайте Nginx с nginx/dev.conf.
 */
const apiProxyTarget = process.env.API_PROXY_TARGET ?? "http://localhost:8000";
const isDev = process.env.NODE_ENV !== "production";

const nextConfig: NextConfig = {
  output: "standalone",
  cacheComponents: true,
  partialPrefetching: true,
  poweredByHeader: false,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    if (!isDev) return [];
    return [{ source: "/api/:path*", destination: `${apiProxyTarget}/api/:path*` }];
  },
};

export default nextConfig;
