import type { NextConfig } from "next";

// In Docker/production, Nginx routes /api to the backend, so these rewrites only matter when
// the browser talks to Next directly (local `pnpm dev`). Standalone output embeds this value
// at build time, hence the API_INTERNAL_URL build arg in the Dockerfile.
const apiInternalUrl = process.env.API_INTERNAL_URL ?? "http://localhost:8000";

// One id per build: names the service worker's caches, so a deploy replaces them (ADR-041).
const buildId = process.env.APP_BUILD_ID || Date.now().toString(36);

// `pnpm dev` only serves its dev assets to localhost; without this, a phone on the LAN or a
// tunnel gets the HTML but no JavaScript, so nothing (sign-in included) works. Dev-only setting.
const allowedDevOrigins = [
  "192.168.*.*",
  "10.*.*.*",
  "*.trycloudflare.com",
  "*.ngrok-free.app",
  "*.ngrok-free.dev",
  ...(process.env.DEV_ALLOWED_ORIGINS?.split(",").map((o) => o.trim()).filter(Boolean) ?? []),
];

const nextConfig: NextConfig = {
  output: "standalone",
  allowedDevOrigins,
  poweredByHeader: false,
  reactStrictMode: true,
  generateBuildId: async () => buildId,
  env: { NEXT_PUBLIC_BUILD_ID: buildId },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiInternalUrl}/api/:path*` }];
  },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          { key: "X-Frame-Options", value: "DENY" },
        ],
      },
    ];
  },
};

export default nextConfig;
