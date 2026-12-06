"use client";

import { Sparkles } from "lucide-react";

import { Button } from "@/components/ui/button";
import { usePwa } from "@/lib/pwa/pwa-provider";
import { cn } from "@/lib/utils";

/** New version installed in the background: reload when the person is ready, never mid-task. */
export function UpdateToast({ className }: { className?: string }) {
  const { updateReady, applyUpdate } = usePwa();
  if (!updateReady) return null;
  return (
    <div role="status" className={cn("fixed inset-x-4 z-40 mx-auto flex max-w-md items-center gap-3 rounded-lg border border-border bg-surface p-3 text-sm text-text shadow-xl", className)}>
      <Sparkles aria-hidden className="size-4 shrink-0 text-accent-text" />
      <p className="flex-1">A new version of FitnessOS is ready.</p>
      <Button size="sm" onClick={applyUpdate}>
        Update
      </Button>
    </div>
  );
}
