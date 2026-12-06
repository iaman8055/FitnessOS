"use client";

import { useQuery } from "@tanstack/react-query";
import { Building2, CalendarClock, CheckCircle2, Circle, Clock, Dumbbell, MailPlus, Smartphone, Users, Wallet } from "lucide-react";
import Link from "next/link";

import { PageHeader, StatCard } from "@/components/data/data";
import { ErrorState } from "@/components/states/error-state";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { AttendanceSummary } from "@/features/analytics/attendance-summary";
import { LeadsSummary } from "@/features/leads/leads-summary";
import { subscriptionTone } from "@/features/billing/gym-subscription-panel";
import { api, unwrap } from "@/lib/api/client";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatDate, formatRelative, humanize } from "@/lib/format";
import { formatMoney } from "@/lib/money";
import { cn } from "@/lib/utils";

const LIMIT_LABEL: Record<string, string> = { "members.max": "Members", "staff.max": "Staff & trainers", "branches.max": "Branches" };

function greeting(timezone: string): string {
  const hour = Number(new Intl.DateTimeFormat("en-GB", { hour: "numeric", hourCycle: "h23", timeZone: timezone }).format(new Date()));
  return hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
}

export function GymDashboard() {
  const { me } = useAuth();
  const { data, error, isPending, refetch } = useQuery({
    queryKey: ["gym", "dashboard"],
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/dashboard")),
    refetchInterval: 60_000,
  });

  if (isPending) {
    return (
      <div className="space-y-6" aria-busy="true">
        <Skeleton className="h-9 w-72" />
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {Array.from({ length: 4 }, (_, i) => (
            <Skeleton key={i} className="h-28" />
          ))}
        </div>
        <Skeleton className="h-64" />
      </div>
    );
  }
  if (error) return <ErrorState error={error} title="Couldn't load the dashboard" onRetry={() => void refetch()} />;

  const setupLeft = data.setup.filter((s) => !s.done);
  const firstName = me?.user.full_name.split(" ")[0] ?? "";

  return (
    <div className="space-y-6">
      <PageHeader
        title={`${greeting(data.timezone)}${firstName ? `, ${firstName}` : ""}`}
        description={`${data.gym_name} at a glance.`}
        actions={
          data.plan && (
            <Link href="/gym/plan" className="flex items-center gap-2 text-sm">
              <span className="text-text-muted">{data.plan.name}</span>
              <Badge tone={subscriptionTone(data.plan.status)}>{humanize(data.plan.status)}</Badge>
            </Link>
          )
        }
      />

      {data.plan?.status === "trialing" && data.plan.trial_ends_at && (
        <Card className="border-info/30 bg-info/5 p-4 text-sm">
          Your trial ends on <strong>{formatDate(data.plan.trial_ends_at)}</strong>. Contact FitnessOS to continue on a paid plan.
        </Card>
      )}

      {(data.members || data.revenue) && (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {data.members && (
            <>
              <Link href="/gym/members" className="block">
                <StatCard
                  label="Active members"
                  value={data.members.active + data.members.frozen + data.members.grace}
                  hint={`${data.members.frozen} frozen · ${data.members.grace} in grace · ${data.members.total} on record`}
                  icon={Users}
                />
              </Link>
              <Link href="/gym/members" className="block">
                <StatCard
                  label="Ending in 7 days"
                  value={data.members.expiring_7_days}
                  hint={`${data.members.sold_this_month} sold this month (${data.members.renewals_this_month} renewals)`}
                  icon={CalendarClock}
                />
              </Link>
            </>
          )}
          {data.revenue && (
            <>
              <Link href="/gym/payments" className="block">
                <StatCard
                  label="Collected this month"
                  value={formatMoney(data.revenue.month_minor, data.revenue.currency)}
                  hint={`${formatMoney(data.revenue.today_minor, data.revenue.currency)} today`}
                  icon={Wallet}
                />
              </Link>
              <StatCard label="Outstanding dues" value={formatMoney(data.revenue.outstanding_minor, data.revenue.currency)} icon={Wallet} />
            </>
          )}
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label="Members with app access" value={data.counts.members_with_app} icon={Smartphone} />
        <StatCard label="Staff" value={data.counts.owners + data.counts.staff} hint={`${data.counts.owners} owner(s)`} icon={Users} />
        <StatCard label="Trainers" value={data.counts.trainers} icon={Dumbbell} />
        <StatCard
          label="Active branches"
          value={data.counts.branches}
          hint={data.counts.pending_invitations ? `${data.counts.pending_invitations} invitation(s) pending` : undefined}
          icon={Building2}
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        {setupLeft.length > 0 && (
          <Card>
            <CardHeader>
              <CardTitle>Finish setting up</CardTitle>
              <CardDescription>
                {data.setup.length - setupLeft.length} of {data.setup.length} done
              </CardDescription>
            </CardHeader>
            <CardContent>
              <ul className="space-y-2">
                {data.setup.map((s) => (
                  <li key={s.key}>
                    <Link href={s.href} className={cn("flex items-center gap-2 text-sm", s.done ? "text-text-muted line-through" : "hover:underline")}>
                      {s.done ? <CheckCircle2 aria-hidden className="size-4 text-success" /> : <Circle aria-hidden className="size-4 text-text-muted" />}
                      {s.title}
                      <span className="sr-only">{s.done ? "(done)" : "(to do)"}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            </CardContent>
          </Card>
        )}

        <Card>
          <CardHeader>
            <CardTitle>Plan limits</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {data.limits.map((l) => {
              const pct = l.limit ? Math.min(100, Math.round((l.used / l.limit) * 100)) : 0;
              return (
                <div key={l.key} className="space-y-1">
                  <div className="flex justify-between text-sm">
                    <span>{LIMIT_LABEL[l.key] ?? l.key}</span>
                    <span className="tabular text-text-muted">
                      {l.used} / {l.limit === null ? "∞" : l.limit}
                    </span>
                  </div>
                  {l.limit !== null && l.limit > 0 && (
                    <div className="h-1.5 overflow-hidden rounded-full bg-surface-muted">
                      <div
                        className={cn("h-full rounded-full", pct >= 100 ? "bg-danger" : pct >= 80 ? "bg-warning" : "bg-lime-strong")}
                        style={{ width: `${pct}%` }}
                      />
                    </div>
                  )}
                </div>
              );
            })}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Recent activity</CardTitle>
          </CardHeader>
          <CardContent>
            {data.recent_activity === null ? (
              <p className="text-sm text-text-muted">The activity log is part of higher plans.</p>
            ) : data.recent_activity.length === 0 ? (
              <p className="text-sm text-text-muted">No activity yet.</p>
            ) : (
              <ul className="space-y-2 text-sm">
                {data.recent_activity.map((a) => (
                  <li key={a.id} className="flex justify-between gap-3">
                    <span className="min-w-0 truncate">
                      {humanize(a.action)}
                      {a.actor_name && <span className="text-text-muted"> · {a.actor_name}</span>}
                    </span>
                    <span className="whitespace-nowrap text-xs text-text-muted">{formatRelative(a.created_at)}</span>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>

      {me?.permissions.includes("attendance.read") && <AttendanceSummary />}

      {me?.permissions.includes("leads.read") && <LeadsSummary />}

      {data.upcoming.length > 0 && (
      <div>
        <h2 className="mb-3 text-sm font-semibold text-text-muted">Coming to your dashboard</h2>
        <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {data.upcoming.map((w) => (
            <li key={w.key} className="flex items-center gap-3 rounded-lg border border-dashed border-border p-4 text-sm">
              <Clock aria-hidden className="size-4 shrink-0 text-text-muted" />
              <span className="flex-1">{w.title}</span>
              <Badge tone="neutral">Phase {w.phase}</Badge>
            </li>
          ))}
        </ul>
      </div>
      )}

      {data.counts.staff + data.counts.trainers === 0 && (
        <Link href="/gym/staff" className="inline-flex items-center gap-2 text-sm font-medium text-accent-text hover:underline">
          <MailPlus aria-hidden className="size-4" /> Invite your team
        </Link>
      )}
    </div>
  );
}
