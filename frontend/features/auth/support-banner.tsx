"use client";

import { LifeBuoy } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatDateTime } from "@/lib/format";

/** Always-visible notice while a platform admin is inside a gym (SECURITY.md §2). */
export function SupportBanner() {
  const { me, switchTenant } = useAuth();
  const router = useRouter();
  const [ending, setEnding] = useState(false);
  if (!me?.support || !me.gym) return null;

  return (
    <div role="status" className="flex flex-wrap items-center gap-3 bg-warning px-4 py-2 text-sm font-medium text-white lg:px-6">
      <LifeBuoy aria-hidden className="size-4 shrink-0" />
      <span className="min-w-0 flex-1">
        Support session in <strong>{me.gym.name}</strong> · {me.support.mode === "write" ? "read and write" : "read only"} · ends{" "}
        {formatDateTime(me.support.expires_at)}
      </span>
      <Button
        size="sm"
        variant="secondary"
        disabled={ending}
        onClick={async () => {
          setEnding(true);
          try {
            await switchTenant(null);
            router.replace(`/platform/gyms/${me.gym!.id}`);
          } finally {
            setEnding(false);
          }
        }}
      >
        {ending ? "Ending…" : "End support session"}
      </Button>
    </div>
  );
}
