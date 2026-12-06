import { serviceWorkerSource } from "@/lib/pwa/sw-source";

export const dynamic = "force-static";

export function GET() {
  return new Response(serviceWorkerSource(process.env.NEXT_PUBLIC_BUILD_ID ?? "dev", process.env.NODE_ENV === "production"), {
    headers: {
      "Content-Type": "application/javascript; charset=utf-8",
      // Browsers re-check the worker on every navigation; never let a proxy pin an old one.
      "Cache-Control": "no-cache, no-store, must-revalidate",
      "Service-Worker-Allowed": "/",
    },
  });
}
