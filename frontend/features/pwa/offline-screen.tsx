"use client";

import { RefreshCw, WifiOff } from "lucide-react";
import Link from "next/link";

import { Button } from "@/components/ui/button";

/** Served by the service worker when a page isn't saved and there's no connection. */
export function OfflineScreen() {
  return (
    <main className="dark flex min-h-dvh flex-col items-center justify-center gap-4 bg-bg p-6 text-center text-text">
      <WifiOff aria-hidden className="size-12 text-lime" />
      <h1 className="font-display text-2xl font-extrabold">You’re offline</h1>
      <p className="max-w-xs text-sm text-text-muted">
        This page isn’t saved on your phone. Your workout and meal plan are, if you’ve opened the app here before.
      </p>
      <div className="flex gap-2">
        <Button onClick={() => window.location.reload()}>
          <RefreshCw aria-hidden /> Try again
        </Button>
        <Button variant="secondary" asChild>
          <Link href="/m/train">Open my plan</Link>
        </Button>
      </div>
    </main>
  );
}
