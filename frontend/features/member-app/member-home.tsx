"use client";

import { useQuery } from "@tanstack/react-query";
import {
  Bell,
  CalendarClock,
  ChevronRight,
  Clock,
  Dumbbell,
  Flame,
  MapPin,
  Snowflake,
  Wallet,
} from "lucide-react";
import Link from "next/link";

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

import { OnboardingGate } from "./onboarding";
import { PtSessionsCard } from "./pt-sessions";
import { formatDate, formatRelative } from "@/lib/format";
import { formatMoney } from "@/lib/money";
import { cn } from "@/lib/utils";

export function useMyMembership() {
  return useQuery({
    queryKey: ["me", "membership"],
    queryFn: async () => unwrap(await api.GET("/api/v1/me/membership")),
  });
}

const STATE_COPY: Record<string, string> = {
  active: "Active",
  frozen: "Frozen",
  grace: "Grace period",
  scheduled: "Starts soon",
  expired: "Expired",
  none: "No membership",
};

function greeting(): string {
  const h = new Date().getHours();
  return h < 5
    ? "Hi"
    : h < 12
      ? "Good morning"
      : h < 17
        ? "Good afternoon"
        : "Good evening";
}

export function MemberHome() {
  const { me } = useAuth();
  const { data, error, isPending, refetch } = useMyMembership();
  const first = me?.user.full_name.split(" ")[0];

  return (
    <OnboardingGate>
      <div className="space-y-5">
        <div className="pt-2">
          <p className="flex items-center gap-1.5 text-sm text-text-muted">
            <MapPin aria-hidden className="size-3.5 text-lime" />{" "}
            {me?.gym?.name}
          </p>
          <h1 className="mt-1 font-display text-3xl font-extrabold tracking-tight">
            {greeting()}
            {first ? `, ${first}` : ""}
          </h1>
        </div>

        {isPending ? (
          <Skeleton className="h-44 rounded-lg" />
        ) : error ? (
          <ErrorState
            error={error}
            title="Couldn't load your membership"
            onRetry={() => void refetch()}
          />
        ) : (
          <MembershipCard data={data} />
        )}

        <TodayWorkout />

        <Visits />

        <InstallCard />

        <PushPrompt />

        <NoticeList unreadOnly />

        <PtSessionsCard />

        <CrowdCard />

        <Notifications />
      </div>
    </OnboardingGate>
  );
}

function MembershipCard({
  data,
}: {
  data: NonNullable<ReturnType<typeof useMyMembership>["data"]>;
}) {
  const c = data.current;
  const next = data.upcoming[0];
  const total = c
    ? Math.max(
        1,
        (Date.parse(c.end_date) - Date.parse(c.start_date)) / 86_400_000 + 1,
      )
    : 1;
  const pct = c?.days_left
    ? Math.max(0, Math.min(100, (c.days_left / total) * 100))
    : 0;
  const warn = c && (c.status === "grace" || (c.days_left ?? 0) <= 7);

  return (
    <section
      aria-label="Your membership"
      className="relative space-y-4 overflow-hidden rounded-3xl bg-gradient-to-br from-graphite-2 via-graphite to-obsidian p-5 ring-1 ring-border"
    >
      <span
        aria-hidden
        className="pointer-events-none absolute -left-12 -top-12 size-40 rounded-full bg-lime/10 blur-3xl"
      />
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-xs uppercase tracking-wide text-text-muted">
            {data.member_code}
          </p>
          <p className="text-xl font-bold">
            {c?.plan_name ?? next?.plan_name ?? "No active membership"}
          </p>
        </div>
        <span
          className={cn(
            "rounded-full px-2.5 py-0.5 text-xs font-semibold",
            data.status === "active"
              ? "bg-lime text-obsidian"
              : data.status === "expired"
                ? "bg-danger/20 text-danger"
                : "bg-surface-muted text-text",
          )}
        >
          {STATE_COPY[data.status] ?? data.status}
        </span>
      </div>

      {c ? (
        <>
          <div className="relative flex items-center gap-5">
            <DaysRing
              pct={pct}
              warn={Boolean(warn)}
              days={c.status === "grace" ? 0 : (c.days_left ?? 0)}
            />
            <div className="min-w-0">
              <p className="text-sm font-semibold">
                {c.status === "grace" ? "Membership ended" : "days left"}
              </p>
              <p className="text-xs text-text-muted">
                of your {c.plan_name} membership
              </p>
            </div>
          </div>
          <p className="flex items-center gap-2 text-sm text-text-muted">
            <CalendarClock aria-hidden className="size-4" />
            {c.status === "grace"
              ? `Ended ${formatDate(c.end_date)}. Renew at the front desk.`
              : `Valid until ${formatDate(c.end_date)}`}
          </p>
          {c.status === "frozen" && (
            <p className="flex items-center gap-2 text-sm text-info">
              <Snowflake aria-hidden className="size-4" /> Your membership is
              frozen; the end date has been extended.
            </p>
          )}
        </>
      ) : next ? (
        <p className="text-sm text-text-muted">
          Starts {formatDate(next.start_date)}.
        </p>
      ) : (
        <p className="text-sm text-text-muted">
          Ask the front desk to start or renew your membership.
        </p>
      )}
      {c && next && (
        <p className="text-sm text-text-muted">
          Next: {next.plan_name} from {formatDate(next.start_date)}
        </p>
      )}

      {data.balance_minor > 0 && (
        <p className="flex items-center gap-2 rounded-md bg-danger/10 px-3 py-2 text-sm text-danger">
          <Wallet aria-hidden className="size-4" />{" "}
          {formatMoney(data.balance_minor, c?.currency ?? "INR")} due. Pay at
          the front desk.
        </p>
      )}
    </section>
  );
}

function DaysRing({
  pct,
  warn,
  days,
}: {
  pct: number;
  warn: boolean;
  days: number;
}) {
  const r = 34;
  const circ = 2 * Math.PI * r;
  return (
    <div className="relative size-24 shrink-0">
      <svg viewBox="0 0 80 80" className="size-full -rotate-90" aria-hidden>
        <circle
          cx="40"
          cy="40"
          r={r}
          fill="none"
          strokeWidth="7"
          className="stroke-graphite-2"
        />
        <circle
          cx="40"
          cy="40"
          r={r}
          fill="none"
          strokeWidth="7"
          strokeLinecap="round"
          strokeDasharray={circ}
          strokeDashoffset={circ * (1 - pct / 100)}
          className={cn(
            "transition-[stroke-dashoffset] duration-700",
            warn ? "stroke-warning" : "stroke-lime",
          )}
        />
      </svg>
      <span
        className={cn(
          "absolute inset-0 flex items-center justify-center font-display text-3xl font-extrabold tabular",
          warn ? "text-warning" : "text-lime",
        )}
      >
        {days}
      </span>
    </div>
  );
}

function Notifications() {
  const { data, isPending } = useMyNotifications(120_000);
  const readAll = useReadAll();

  return (
    <section aria-labelledby="updates-heading" className="space-y-3">
      <div className="flex items-center justify-between">
        <h2
          id="updates-heading"
          className="flex items-center gap-2 font-semibold"
        >
          <Bell aria-hidden className="size-4" /> Updates
          {data && data.unread > 0 && (
            <span className="rounded-full bg-lime px-2 text-xs font-bold text-obsidian">
              {data.unread}
            </span>
          )}
        </h2>
        {data && data.unread > 0 && (
          <button
            type="button"
            className="text-xs text-text-muted hover:text-text"
            onClick={() => readAll.mutate()}
            disabled={readAll.isPending}
          >
            Mark all read
          </button>
        )}
      </div>
      {isPending ? (
        <Skeleton className="h-20" />
      ) : (
        <NotificationList items={data?.items ?? []} limit={10} tone="dark" />
      )}
    </section>
  );
}

function Visits() {
  const { data } = useMyAttendance();
  if (!data) return null;
  return (
    <section aria-label="Your visits" className="grid grid-cols-2 gap-3">
      <div className="rounded-2xl bg-graphite p-4 ring-1 ring-border">
        <Flame aria-hidden className="size-5 text-lime" />
        <p className="mt-2 tabular font-display text-3xl font-extrabold leading-none">
          {data.visits_this_month}
        </p>
        <p className="mt-1 text-xs text-text-muted">Visits this month</p>
      </div>
      <div className="rounded-2xl bg-graphite p-4 ring-1 ring-border">
        <CalendarClock aria-hidden className="size-5 text-lime" />
        <p className="mt-2 text-lg font-bold leading-tight">
          {data.last_visit_at ? formatRelative(data.last_visit_at) : "Not yet"}
        </p>
        <p className="mt-1 text-xs text-text-muted">Last visit</p>
      </div>
    </section>
  );
}

/** Next session from the assigned workout plan (same query/cache as the Train screen). */
function TodayWorkout() {
  const { data } = useQuery({
    queryKey: ["me", "workout"],
    queryFn: async () => unwrap(await api.GET("/api/v1/me/workouts/plan")),
    retry: false,
  });
  const w = data?.workout;
  if (!w) return null; // no plan yet, or workouts aren't in the gym's plan
  const active = w.active_log;
  const day =
    w.version.days.find(
      (d) => d.id === (active?.day_id ?? w.suggested_day_id),
    ) ?? w.version.days[0];
  if (!day) return null;
  const minutes =
    day.est_duration_min ??
    Math.round(
      day.exercises.reduce(
        (n, e) => n + e.sets * (45 + (e.rest_sec ?? 60)),
        0,
      ) / 60,
    );
  const muscles = [
    ...new Set(
      day.exercises.map((e) => e.exercise.primary_muscle).filter(Boolean),
    ),
  ].slice(0, 3);

  return (
    <Link
      href="/m/train"
      className="group relative block overflow-hidden rounded-3xl bg-lime p-5 text-obsidian shadow-xl shadow-lime/15 transition active:scale-[0.99]"
    >
      <span
        aria-hidden
        className="pointer-events-none absolute -right-8 -top-8 size-36 rounded-full bg-white/25 blur-2xl"
      />
      <Dumbbell
        aria-hidden
        className="pointer-events-none absolute -bottom-4 -right-3 size-28 rotate-[-20deg] text-obsidian/10"
      />
      <p className="relative text-xs font-bold uppercase tracking-widest text-obsidian/70">
        {active ? "Continue your workout" : "Today's workout"}
      </p>
      <p className="relative mt-1 font-display text-2xl font-extrabold leading-tight">
        {day.title}
      </p>
      <p className="relative mt-1 text-sm capitalize text-obsidian/70">
        {muscles.join(" · ")}
      </p>
      <div className="relative mt-4 flex items-center gap-4 text-sm font-semibold">
        <span className="flex items-center gap-1.5">
          <Dumbbell aria-hidden className="size-4" /> {day.exercises.length}{" "}
          exercises
        </span>
        <span className="flex items-center gap-1.5">
          <Clock aria-hidden className="size-4" /> ~{minutes} min
        </span>
        <span className="ml-auto flex size-10 items-center justify-center rounded-full bg-obsidian text-lime transition group-hover:translate-x-0.5">
          <ChevronRight aria-hidden className="size-5" />
        </span>
      </div>
      {w.workouts_last_30_days > 0 && (
        <p className="relative mt-3 flex items-center gap-1 text-xs font-semibold text-obsidian/70">
          <Flame aria-hidden className="size-3.5" /> {w.workouts_last_30_days}{" "}
          workouts in the last 30 days
        </p>
      )}
    </Link>
  );
}
