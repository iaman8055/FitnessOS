"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";

import { Skeleton } from "@/components/ui/skeleton";
import type { Surface } from "@/config/navigation";
import { useAuth } from "@/lib/auth/auth-provider";
import { canAccess, homeFor } from "@/lib/auth/routing";

/**
 * Client-side role gate for a surface. Signed-out visitors go to /login; signed-in users on the
 * wrong surface go to their own home. UX only: the API authorises every request.
 */
export function AuthGate({ surface, children }: { surface: Surface; children: ReactNode }) {
  const { status, me } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  // Offline start-up only opens the member app, read-only from the saved copy (ADR-041).
  const allowed =
    (status === "authenticated" || (status === "offline" && surface === "member")) && me !== undefined && canAccess(me, surface);

  useEffect(() => {
    if (status === "anonymous" || (status === "offline" && surface !== "member")) router.replace(`/login?next=${encodeURIComponent(pathname)}`);
    else if (status === "authenticated" && me && !canAccess(me, surface)) router.replace(homeFor(me));
  }, [status, me, surface, pathname, router]);

  if (!allowed) {
    return (
      <div aria-busy="true" aria-label="Loading your account" className="flex min-h-dvh items-center justify-center p-6">
        <div className="w-full max-w-sm space-y-3">
          <Skeleton className="h-8 w-1/2" />
          <Skeleton className="h-4 w-full" />
          <Skeleton className="h-4 w-5/6" />
        </div>
      </div>
    );
  }
  return <>{children}</>;
}
