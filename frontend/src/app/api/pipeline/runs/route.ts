import type { NextRequest } from "next/server";

import { proxyToBackend } from "@/lib/proxy-backend";

export const dynamic = "force-dynamic";

export async function GET(req: NextRequest) {
  const limit = req.nextUrl.searchParams.get("limit");
  return proxyToBackend(req, "/pipeline/runs", {
    searchParams: limit ? `limit=${encodeURIComponent(limit)}` : undefined,
  });
}
