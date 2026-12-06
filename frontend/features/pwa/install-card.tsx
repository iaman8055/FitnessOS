"use client";

import { Download, Share, SquarePlus, X } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { usePwa } from "@/lib/pwa/pwa-provider";
import { useSnooze } from "@/lib/pwa/local-flag";

/** "Add FitnessOS to your home screen": the browser's dialog where there is one, steps on iPhone. */
export function InstallCard() {
  const { standalone, canPromptInstall, promptInstall, ios } = usePwa();
  const [snoozed, snooze] = useSnooze("install", 30);
  const [steps, setSteps] = useState(false);
  if (standalone || snoozed || (!canPromptInstall && !ios)) return null;
  return (
    <section aria-label="Install the app" className="relative rounded-lg border border-lime/40 bg-graphite p-4">
      <button type="button" aria-label="Not now" onClick={snooze} className="absolute right-2 top-2 p-1 text-text-muted hover:text-text">
        <X className="size-4" />
      </button>
      <p className="pr-6 font-semibold">Put FitnessOS on your home screen</p>
      <p className="mt-1 text-sm text-text-muted">Opens like an app, works at the gym without signal, and can send you reminders.</p>
      {canPromptInstall ? (
        <Button className="mt-3" onClick={() => void promptInstall()}>
          <Download aria-hidden /> Install
        </Button>
      ) : steps ? (
        <ol className="mt-3 space-y-2 text-sm">
          <li className="flex items-center gap-2">
            <Share aria-hidden className="size-4 text-lime" /> Tap <span className="font-semibold">Share</span> in Safari’s toolbar
          </li>
          <li className="flex items-center gap-2">
            <SquarePlus aria-hidden className="size-4 text-lime" /> Choose <span className="font-semibold">Add to Home Screen</span>
          </li>
          <li className="text-text-muted">Then open FitnessOS from your home screen. Notifications on iPhone need this.</li>
        </ol>
      ) : (
        <Button className="mt-3" variant="secondary" onClick={() => setSteps(true)}>
          Show me how
        </Button>
      )}
    </section>
  );
}
