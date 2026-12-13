import type { NextConfig } from "next";

// Where the Python backend runs. The browser only ever talks to Next.js,
// which forwards /api/* here, so no keys or CORS setup are needed.
const BACKEND_URL = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${BACKEND_URL}/api/:path*` },
    ];
  },
  experimental: {
    // AI replies can be slow; the default forwarding limit is 30 seconds.
    proxyTimeout: 120_000,
  },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
