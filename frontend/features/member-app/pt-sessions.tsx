"use client";

import { useQuery } from "@tanstack/react-query";
import { CalendarClock } from "lucide-react";

import { api, unwrap } from "@/lib/api/client";

const when = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });

/** Upcoming personal-training sessions (read-only; the trainer or front desk books them). */
export function PtSessionsCard() {
  const { data } = useQuery({
    queryKey: ["me", "pt-sessions"],
    queryFn: async () => unwrap(await api.GET("/api/v1/me/pt-sessions")),
  });
  if (!data || data.upcoming.length === 0) return null;
  return (
    <section aria-labelledby="pt-heading" className="space-y-2 rounded-lg border border-border p-4">
      <h2 id="pt-heading" className="flex items-center gap-2 font-semibold">
        <CalendarClock aria-hidden className="size-4 text-lime" /> Training sessions
      </h2>
      <ul className="space-y-2">
        {data.upcoming.slice(0, 3).map((s) => (
          <li key={s.id} className="text-sm">
            <p className="font-medium">{when(s.starts_at)}</p>
            <p className="text-xs text-text-muted">
              {s.trainer_name ?? "Your trainer"}
              {s.branch_name ? ` · ${s.branch_name}` : ""}
            </p>
          </li>
        ))}
      </ul>
      <p className="text-xs text-text-muted">To change a session, message your trainer or ask at the front desk.</p>
    </section>
  );
}
