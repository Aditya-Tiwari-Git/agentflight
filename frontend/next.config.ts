import type { NextConfig } from "next";
import path from "node:path";
const nextConfig: NextConfig = { output: "export", trailingSlash: true, images: { unoptimized: true }, devIndicators: false, turbopack: { root: path.resolve(process.cwd(), "..") } };
export default nextConfig;
