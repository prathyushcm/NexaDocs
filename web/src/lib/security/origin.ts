import { NextResponse, type NextRequest } from "next/server";

/**
 * Verifies same-origin for cookie-authenticated state-changing requests.
 * Rejects `Sec-Fetch-Site: cross-site` and mismatched `Origin` headers.
 */
export function verifySameOrigin(request: NextRequest): NextResponse | null {
  const secFetchSite = request.headers.get("sec-fetch-site")?.trim().toLowerCase();
  if (secFetchSite === "cross-site") {
    return NextResponse.json({ error: "Cross-site request blocked." }, { status: 403 });
  }

  const origin = request.headers.get("origin");
  if (!origin) return null;

  try {
    const parsedOrigin = new URL(origin);
    const allowedHosts = new Set<string>([request.nextUrl.host.toLowerCase()]);
    const hostHeader = request.headers.get("host")?.trim().toLowerCase();
    if (hostHeader) allowedHosts.add(hostHeader);

    if (!allowedHosts.has(parsedOrigin.host.toLowerCase())) {
      return NextResponse.json({ error: "Invalid request origin." }, { status: 403 });
    }
    return null;
  } catch {
    return NextResponse.json({ error: "Invalid request origin." }, { status: 403 });
  }
}
