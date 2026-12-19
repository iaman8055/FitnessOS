"use client";

import {
  Building2,
  Dumbbell,
  LifeBuoy,
  Plus,
  UserRound,
  Users,
} from "lucide-react";
import Link from "next/link";

import { PageHeader, StatCard, Table, Td, Th } from "@/components/data/data";
import { EmptyState } from "@/components/states/empty-state";
import { ErrorState } from "@/components/states/error-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDate, humanize, statusTone } from "@/lib/format";

import { useDashboard } from "./api";

const STATUS_ORDER = [
  "active",
  "trial",
  "past_due",
  "suspended",
  "expired",
  "closed",
];
const monthLabel = new Intl.DateTimeFormat("en-IN", {
  month: "short",
  year: "numeric",
});

export function PlatformOverview() {
  const { data, error, isPending, refetch } = useDashboard();

  const header = (
    <PageHeader
      title="Overview"
      description="Live counts across every gym on the platform."
      actions={
        <Button asChild>
          <Link href="/platform/gyms/new">
            <Plus aria-hidden /> Register gym
          </Link>
        </Button>
      }
    />
  );

  if (isPending) {
    return (
      <div className="space-y-6">
        {header}
        <div
          className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4"
          aria-busy="true"
        >
          {Array.from({ length: 4 }, (_, i) => (
            <Skeleton key={i} className="h-28" />
          ))}
        </div>
      </div>
    );
  }
  if (error) {
    return (
      <div className="space-y-6">
        {header}
        <ErrorState
          error={error}
          title="Couldn't load the platform overview"
          onRetry={() => void refetch()}
        />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {header}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="Gyms"
          value={data.gyms_total}
          hint={`${data.gyms_new_30d} new in the last 30 days`}
          icon={Building2}
        />
        <StatCard
          label="Active members"
          value={data.members_active}
          icon={Users}
        />
        <StatCard
          label="Staff & owners"
          value={data.staff_active}
          hint={`${data.trainers_active} trainers`}
          icon={Dumbbell}
        />
        <StatCard
          label="User accounts"
          value={data.users_total}
          hint={
            data.active_support_sessions
              ? `${data.active_support_sessions} support session(s) open`
              : undefined
          }
          icon={data.active_support_sessions ? LifeBuoy : UserRound}
        />
      </div>

      {data.gyms_total === 0 ? (
        <EmptyState
          icon={Building2}
          title="No gyms yet"
          description="Register the first gym. Its owner gets an email invitation to set a password."
          action={
            <Button asChild>
              <Link href="/platform/gyms/new">Register gym</Link>
            </Button>
          }
        />
      ) : (
        <div className="grid gap-4 lg:grid-cols-3">
          <Card>
            <CardHeader>
              <CardTitle>Gyms by status</CardTitle>
            </CardHeader>
            <CardContent>
              <ul className="space-y-2">
                {STATUS_ORDER.filter((s) => data.gyms_by_status[s]).map((s) => (
                  <li
                    key={s}
                    className="flex items-center justify-between text-sm"
                  >
                    <Badge tone={statusTone(s)}>{humanize(s)}</Badge>
                    <span className="tabular font-semibold">
                      {data.gyms_by_status[s]}
                    </span>
                  </li>
                ))}
              </ul>
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>New gyms per month</CardTitle>
            </CardHeader>
            <CardContent>
              <ul className="space-y-2">
                {data.signups_by_month.map((m) => (
                  <li
                    key={m.month}
                    className="flex items-center justify-between text-sm"
                  >
                    <span className="text-text-muted">
                      {monthLabel.format(new Date(`${m.month}-01T00:00:00`))}
                    </span>
                    <span className="tabular font-semibold">{m.count}</span>
                  </li>
                ))}
              </ul>
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Recently registered</CardTitle>
            </CardHeader>
            <CardContent className="p-0 pb-2">
              <Table className="min-w-0">
                <thead className="sr-only">
                  <tr>
                    <Th>Gym</Th>
                    <Th>Status</Th>
                  </tr>
                </thead>
                <tbody>
                  {data.recent_gyms.map((g) => (
                    <tr key={g.id}>
                      <Td>
                        <Link
                          href={`/platform/gyms/${g.id}`}
                          className="font-medium hover:underline"
                        >
                          {g.name}
                        </Link>
                        <p className="text-xs text-text-muted">
                          {formatDate(g.created_at)}
                        </p>
                      </Td>
                      <Td className="text-right">
                        <Badge tone={statusTone(g.status)}>
                          {humanize(g.status)}
                        </Badge>
                      </Td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
