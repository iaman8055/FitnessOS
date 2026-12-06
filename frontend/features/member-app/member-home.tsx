"use client";

import { useQuery } from "@tanstack/react-query";
import { Bell, CalendarClock, Snowflake, Wallet } from "lucide-react";

import { ErrorState } from "@/components/states/error-state";
import { Skeleton } from "@/components/ui/skeleton";
import { api, unwrap } from "@/lib/api/client";
import { useAuth } from "@/lib/auth/auth-provider";
import { CrowdCard } from "@/features/analytics/crowd-card";
import { NoticeList } from "@/features/community/member-community";
import { useMyAttendance } from "@/features/attendance/api";
import { useMyNotifications, useReadAll } from "@/features/notifications/api";
import { NotificationList } from "@/features/notifications/inbox";
import { InstallCard } from "@/features/pwa/install-card";
import { PushPrompt } from "@/features/pwa/push-prompt";

import { PtSessionsCard } from "./pt-sessions";
import { formatDate, formatRelative } from "@/lib/format";
import { formatMoney } from "@/lib/money";
import { cn } from "@/lib/utils";

export function useMyMembership() {
  return useQuery({ queryKey: ["me", "membership"], queryFn: async () => unwrap(await api.GET("/api/v1/me/membership")) });
}

const STATE_COPY: Record<string, string> = {
  active: "Active",
  frozen: "Frozen",
  grace: "Grace period",
  scheduled: "Starts soon",
  expired: "Expired",
  none: "No membership",
};

export function MemberHome() {
  const { me } = useAuth();
  const { data, error, isPending, refetch } = useMyMembership();
  const first = me?.user.full_name.split(" ")[0];

  return (
    <div className="space-y-5">
      <div className="pt-2">
        <p className="text-sm text-text-muted">{me?.gym?.name}</p>
        <h1 className="font-display text-3xl font-extrabold tracking-tight">Hi{first ? `, ${first}` : ""}</h1>
      </div>

      {isPending ? (
        <Skeleton className="h-44 rounded-lg" />
      ) : error ? (
        <ErrorState error={error} title="Couldn't load your membership" onRetry={() => void refetch()} />
      ) : (
        <MembershipCard data={data} />
      )}

      <InstallCard />

      <PushPrompt />

      <NoticeList unreadOnly />

      <PtSessionsCard />

      <Visits />

      <CrowdCard />

      <Notifications />
    </div>
  );
}

function MembershipCard({ data }: { data: NonNullable<ReturnType<typeof useMyMembership>["data"]> }) {
  const c = data.current;
  const next = data.upcoming[0];
  const total = c ? Math.max(1, (Date.parse(c.end_date) - Date.parse(c.start_date)) / 86_400_000 + 1) : 1;
  const pct = c?.days_left ? Math.max(0, Math.min(100, (c.days_left / total) * 100)) : 0;
  const warn = c && (c.status === "grace" || (c.days_left ?? 0) <= 7);

  return (
    <section aria-label="Your membership" className="space-y-4 rounded-lg bg-graphite p-5">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-xs uppercase tracking-wide text-text-muted">{data.member_code}</p>
          <p className="text-xl font-bold">{c?.plan_name ?? next?.plan_name ?? "No active membership"}</p>
        </div>
        <span
          className={cn(
            "rounded-full px-2.5 py-0.5 text-xs font-semibold",
            data.status === "active" ? "bg-lime text-obsidian" : data.status === "expired" ? "bg-danger/20 text-danger" : "bg-surface-muted text-text",
          )}
        >
          {STATE_COPY[data.status] ?? data.status}
        </span>
      </div>

      {c ? (
        <>
          <div>
            <p className={cn("font-display text-5xl font-extrabold tabular", warn ? "text-warning" : "text-lime")}>
              {c.status === "grace" ? 0 : (c.days_left ?? 0)}
              <span className="ml-2 text-base font-semibold text-text-muted">days left</span>
            </p>
            <div className="mt-3 h-2 overflow-hidden rounded-full bg-graphite-2" aria-hidden>
              <div className={cn("h-full rounded-full", warn ? "bg-warning" : "bg-lime")} style={{ width: `${pct}%` }} />
            </div>
          </div>
          <p className="flex items-center gap-2 text-sm text-text-muted">
            <CalendarClock aria-hidden className="size-4" />
            {c.status === "grace" ? `Ended ${formatDate(c.end_date)}. Renew at the front desk.` : `Valid until ${formatDate(c.end_date)}`}
          </p>
          {c.status === "frozen" && (
            <p className="flex items-center gap-2 text-sm text-info">
              <Snowflake aria-hidden className="size-4" /> Your membership is frozen; the end date has been extended.
            </p>
          )}
        </>
      ) : next ? (
        <p className="text-sm text-text-muted">Starts {formatDate(next.start_date)}.</p>
      ) : (
        <p className="text-sm text-text-muted">Ask the front desk to start or renew your membership.</p>
      )}
      {c && next && <p className="text-sm text-text-muted">Next: {next.plan_name} from {formatDate(next.start_date)}</p>}

      {data.balance_minor > 0 && (
        <p className="flex items-center gap-2 rounded-md bg-danger/10 px-3 py-2 text-sm text-danger">
          <Wallet aria-hidden className="size-4" /> {formatMoney(data.balance_minor, c?.currency ?? "INR")} due. Pay at the front desk.
        </p>
      )}
    </section>
  );
}

function Notifications() {
  const { data, isPending } = useMyNotifications(120_000);
  const readAll = useReadAll();

  return (
    <section aria-labelledby="updates-heading" className="space-y-3">
      <div className="flex items-center justify-between">
        <h2 id="updates-heading" className="flex items-center gap-2 font-semibold">
          <Bell aria-hidden className="size-4" /> Updates
          {data && data.unread > 0 && <span className="rounded-full bg-lime px-2 text-xs font-bold text-obsidian">{data.unread}</span>}
        </h2>
        {data && data.unread > 0 && (
          <button type="button" className="text-xs text-text-muted hover:text-text" onClick={() => readAll.mutate()} disabled={readAll.isPending}>
            Mark all read
          </button>
        )}
      </div>
      {isPending ? <Skeleton className="h-20" /> : <NotificationList items={data?.items ?? []} limit={10} tone="dark" />}
    </section>
  );
}

function Visits() {
  const { data } = useMyAttendance();
  if (!data) return null;
  return (
    <section aria-label="Your visits" className="grid grid-cols-2 gap-3">
      <div className="rounded-lg border border-border p-4">
        <p className="text-xs text-text-muted">Visits this month</p>
        <p className="tabular font-display text-2xl font-extrabold">{data.visits_this_month}</p>
      </div>
      <div className="rounded-lg border border-border p-4">
        <p className="text-xs text-text-muted">Last visit</p>
        <p className="text-sm font-semibold">{data.last_visit_at ? formatRelative(data.last_visit_at) : "Not yet"}</p>
      </div>
    </section>
  );
}
