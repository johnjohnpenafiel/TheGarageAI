import type { NextRequest } from "next/server";

import { proxyToBackend } from "@/lib/proxy-backend";

export const dynamic = "force-dynamic";

export async function POST(req: NextRequest) {
  // Forward the chosen format ({format: "Brief" | "Deep Dive" | "Roundup"}).
  // An empty body falls back to the backend default (Deep Dive).
  const body = await req.text();
  return proxyToBackend(req, "/pipeline/run", {
    method: "POST",
    body: body || undefined,
  });
}
