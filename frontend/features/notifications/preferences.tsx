"use client";

import { useQuery } from "@tanstack/react-query";
import { BellRing, BellOff } from "lucide-react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { ErrorState } from "@/components/states/error-state";
import { cn } from "@/lib/utils";

import {
  currentPushSubscription,
  notificationError,
  pushSupported,
  useDisablePush,
  useEnablePush,
  usePreferences,
  useUpdatePreference,
  type ExternalChannel,
  type Preferences,
} from "./api";

const COLUMNS: { key: ExternalChannel; label: string }[] = [
  { key: "push", label: "Push" },
  { key: "email", label: "Email" },
  { key: "whatsapp", label: "WhatsApp" },
];

/** Per-type channel choices. In-app is always on: the bell / Updates list is the record. */
export function NotificationPreferencesCard({ tone = "light" }: { tone?: "light" | "dark" }) {
  const { data, error, isPending, refetch } = usePreferences();
  const update = useUpdatePreference();

  return (
    <Card className={cn(tone === "dark" && "border-border bg-transparent")}>
      <CardHeader>
        <CardTitle>Notifications</CardTitle>
        <CardDescription>Everything also appears in the app. Choose where else you hear about each kind.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {isPending ? (
          <Skeleton className="h-40" />
        ) : error ? (
          <ErrorState error={error} title="Couldn't load your notification settings" onRetry={() => void refetch()} />
        ) : (
          <>
            <PushDevice prefs={data} />
            {update.error && <Alert tone="danger">{notificationError(update.error)}</Alert>}
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-text-muted">
                    <th className="py-2 pr-3 font-medium">Notification</th>
                    {COLUMNS.map((c) => (
                      <th key={c.key} className="px-2 py-2 text-center font-medium">
                        {c.label}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {data.types.map((t) => (
                    <tr key={t.type} className="border-t border-border">
                      <td className="py-2.5 pr-3">
                        <p className="font-medium">{t.label}</p>
                        <p className="text-xs text-text-muted">{t.description}</p>
                      </td>
                      {COLUMNS.map((c) => {
                        const channel = data.channels.find((x) => x.channel === c.key);
                        const available = channel?.available ?? false;
                        return (
                          <td key={c.key} className="px-2 py-2.5 text-center">
                            <input
                              type="checkbox"
                              className="size-4 accent-lime disabled:opacity-40"
                              aria-label={`${t.label} by ${c.label}`}
                              title={available ? undefined : (channel?.reason ?? undefined)}
                              checked={available && t[c.key]}
                              disabled={!available || update.isPending}
                              onChange={(e) => update.mutate({ type: t.type, channel: c.key, enabled: e.target.checked })}
                            />
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <ul className="space-y-0.5 text-xs text-text-muted">
              {data.channels
                .filter((c) => !c.available && c.reason)
                .map((c) => (
                  <li key={c.channel}>{c.reason}</li>
                ))}
              {data.channels.find((c) => c.channel === "whatsapp")?.available && (
                <li>WhatsApp messages are only sent when you tick them here. Reply STOP on WhatsApp at any time to stop them all.</li>
              )}
            </ul>
          </>
        )}
      </CardContent>
    </Card>
  );
}

function PushDevice({ prefs }: { prefs: Preferences }) {
  const supported = pushSupported();
  const here = useQuery({ queryKey: ["push", "this-device"], queryFn: currentPushSubscription, enabled: supported, staleTime: Infinity });
  const enable = useEnablePush();
  const disable = useDisablePush();
  if (!prefs.push_public_key) return null;
  if (!supported) return <p className="text-xs text-text-muted">This browser can’t receive push notifications. On iPhone, add the app to your Home Screen first.</p>;
  const on = Boolean(here.data);
  const err = enable.error ?? disable.error;
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-md bg-surface-muted p-3 text-sm">
      <p>
        {on ? "Push notifications are on for this device." : "Get push notifications on this device."}
        {prefs.push_devices > (on ? 1 : 0) && <span className="text-text-muted"> ({prefs.push_devices} device{prefs.push_devices === 1 ? "" : "s"} in total)</span>}
      </p>
      {on ? (
        <Button size="sm" variant="secondary" disabled={disable.isPending} onClick={() => disable.mutate(undefined, { onSettled: () => void here.refetch() })}>
          <BellOff aria-hidden /> Turn off here
        </Button>
      ) : (
        <Button size="sm" disabled={enable.isPending} onClick={() => enable.mutate(prefs.push_public_key ?? "", { onSettled: () => void here.refetch() })}>
          <BellRing aria-hidden /> Turn on
        </Button>
      )}
      {err && <p className="w-full text-xs text-danger">{err instanceof Error && !("detail" in err) ? err.message : notificationError(err)}</p>}
    </div>
  );
}
