/** Jobbr web. The browser only ever talks to this origin; /api and the simulated portal are proxied to the API.
 *  JOBBR_STATIC=1 builds a static, read-only demo instead (used for GitHub Pages; see docs/hosting.md). */
const API = (process.env.JOBBR_API_URL || "http://127.0.0.1:8000").replace(/\/$/, "");
const STATIC = process.env.JOBBR_STATIC === "1";
const BASE_PATH = (process.env.NEXT_PUBLIC_BASE_PATH || "").replace(/\/$/, "");

/** @type {import('next').NextConfig} */
const common = { poweredByHeader: false, reactStrictMode: true, eslint: { ignoreDuringBuilds: true } };

const nextConfig = STATIC
  ? { ...common, output: "export", basePath: BASE_PATH || undefined, trailingSlash: true, images: { unoptimized: true } }
  : {
      ...common,
      output: "standalone",
      async rewrites() {
        return [
          { source: "/api/:path*", destination: `${API}/api/:path*` },
          { source: "/mock-portal/:path*", destination: `${API}/mock-portal/:path*` },
          { source: "/mock-portal", destination: `${API}/mock-portal/` },
        ];
      },
      async headers() {
        return [{ source: "/:path*", headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "no-referrer" },
          { key: "X-Frame-Options", value: "DENY" },
        ] }];
      },
    };
export default nextConfig;
