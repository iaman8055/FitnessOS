"use client";

import { BellRing } from "lucide-react";
import { useSyncExternalStore } from "react";

import { Button } from "@/components/ui/button";
import { notificationError, pushSupported, useEnablePush, usePreferences } from "@/features/notifications/api";
import { useSnooze } from "@/lib/pwa/local-flag";
import { usePwa } from "@/lib/pwa/pwa-provider";

const permission = () => (typeof Notification === "undefined" ? "unsupported" : Notification.permission);
const noop = () => () => undefined;

/**
 * Ask for notification permission only after explaining why, and only from a tap (browsers
 * penalise prompts on load). Hidden once decided, for 14 days after "Not now", and on iPhone
 * until the app is installed (Safari tabs can't receive push).
 */
export function PushPrompt() {
  const { online } = usePwa();
  const perm = useSyncExternalStore(noop, permission, () => "unsupported");
  const [snoozed, snooze] = useSnooze("push", 14);
  const prefs = usePreferences();
  const enable = useEnablePush();
  const key = prefs.data?.push_public_key;
  if (!online || snoozed || perm !== "default" || !key || !pushSupported() || enable.isSuccess) return null;
  return (
    <section aria-label="Notifications" className="rounded-lg border border-border bg-graphite p-4">
      <p className="flex items-center gap-2 font-semibold">
        <BellRing aria-hidden className="size-4 text-lime" /> Get reminders on this phone
      </p>
      <p className="mt-1 text-sm text-text-muted">Renewal reminders, new plans from your trainer and gym notices. Choose exactly which in Profile.</p>
      {enable.error && <p className="mt-2 text-xs text-danger">{enable.error instanceof Error && !("detail" in enable.error) ? enable.error.message : notificationError(enable.error)}</p>}
      <div className="mt-3 flex gap-2">
        <Button disabled={enable.isPending} onClick={() => enable.mutate(key)}>
          Turn on
        </Button>
        <Button variant="ghost" onClick={snooze}>
          Not now
        </Button>
      </div>
    </section>
  );
}
