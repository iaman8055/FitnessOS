import { NextResponse, type NextRequest } from "next/server";

/**
 * UX-only route guard (ARCHITECTURE §12): without a refresh cookie there is no session, so send
 * the visitor to sign in before rendering a protected surface. It never authorises anything:
 * the API checks every request, and <AuthGate> checks the role client-side.
 */
const REFRESH_COOKIES = ["__Host-fos_rt", "fos_rt"];

export function proxy(request: NextRequest) {
  const hasSession = REFRESH_COOKIES.some((name) => request.cookies.has(name));
  if (hasSession) return NextResponse.next();
  const url = request.nextUrl.clone();
  url.pathname = "/login";
  url.search = `?next=${encodeURIComponent(request.nextUrl.pathname + request.nextUrl.search)}`;
  return NextResponse.redirect(url);
}

export const config = {
  matcher: ["/platform/:path*", "/gym/:path*", "/trainer/:path*", "/m/:path*", "/select-gym"],
};
