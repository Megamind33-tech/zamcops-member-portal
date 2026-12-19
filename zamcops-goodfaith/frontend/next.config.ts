import path from "node:path";
import type { NextConfig } from "next";

// This app lives inside a larger repository that has its own Next.js project at the root.
// Pin the root so Next never picks up that project's middleware or lockfile.
const root = path.resolve(__dirname);

const nextConfig: NextConfig = {
  outputFileTracingRoot: root,
  turbopack: { root },
};

export default nextConfig;
