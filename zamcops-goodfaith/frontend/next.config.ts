import path from "node:path";
import type { NextConfig } from "next";

// This app lives inside a larger repository that has its own Next.js project at the root.
// Pin the root so Next never picks up that project's middleware or lockfile.
const root = path.resolve(__dirname);

// Browser-side protections. No Content-Security-Policy yet: the theme bootstrap in app/layout.tsx is an
// inline script, so a strict CSP needs a nonce first.
const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" }, // the portal is never embedded: stops clickjacking of the pay and submit buttons
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=()" },
  { key: "Strict-Transport-Security", value: "max-age=31536000; includeSubDomains" }, // ignored by browsers over plain http
];

const nextConfig: NextConfig = {
  outputFileTracingRoot: root,
  turbopack: { root },
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
};

export default nextConfig;
