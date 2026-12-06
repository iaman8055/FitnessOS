"use client";

import { WifiOff } from "lucide-react";

import { useAuth } from "@/lib/auth/auth-provider";
import { formatRelative } from "@/lib/format";
import { readSnapshot } from "@/lib/offline/snapshot";
import { usePwa } from "@/lib/pwa/pwa-provider";

/** "Saved for offline" notice (DESIGN_SYSTEM §offline): read-only, nothing is queued. */
export function OfflineBanner() {
  const { online } = usePwa();
  const { status } = useAuth();
  if (online && status !== "offline") return null;
  const saved = readSnapshot()?.savedAt;
  return (
    <div role="status" className="sticky top-[calc(3.5rem+env(safe-area-inset-top))] z-10 -mx-4 mb-3 flex items-start gap-2 border-y border-warning/40 bg-warning/10 px-4 py-2 text-xs text-text">
      <WifiOff aria-hidden className="mt-0.5 size-4 shrink-0 text-warning" />
      <p>
        <span className="font-semibold">You’re offline.</span> Showing what’s saved on this phone
        {saved ? ` (updated ${formatRelative(new Date(saved).toISOString())})` : ""}. Logging sets, meals or anything else needs a connection.
      </p>
    </div>
  );
}
