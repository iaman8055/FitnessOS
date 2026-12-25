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
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { QuoteLoader } from "@/components/states/quote-loader";
import { formatDate, humanize, statusTone } from "@/lib/format";

import { useDashboard } from "./api";
import { BarChart, ColumnChart } from "./charts";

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
      title="Dashboard"
      description="Live counts and growth across every gym on the platform."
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
        <QuoteLoader label="Loading dashboard" className="min-h-96" />
      </div>
    );
  }
  if (error) {
    return (
      <div className="space-y-6">
        {header}
        <ErrorState
          error={error}
          title="Couldn't load the dashboard"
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
          <Card className="lg:col-span-2">
            <CardHeader>
              <CardTitle>New gyms per month</CardTitle>
              <CardDescription>
                Gyms registered in each of the last{" "}
                {data.signups_by_month.length} months.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <ColumnChart
                caption="New gyms registered per month"
                valueLabel="New gyms"
                data={data.signups_by_month.map((m) => ({
                  key: m.month,
                  label: monthLabel.format(new Date(`${m.month}-01T00:00:00`)),
                  value: m.count,
                }))}
              />
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Gyms by status</CardTitle>
              <CardDescription>
                {data.gyms_total} gyms in total.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <BarChart
                caption="Gyms by subscription status"
                valueLabel="Gyms"
                data={STATUS_ORDER.filter((st) => data.gyms_by_status[st]).map(
                  (st) => ({
                    key: st,
                    label: humanize(st),
                    value: data.gyms_by_status[st] ?? 0,
                  }),
                )}
                renderLabel={(d) => (
                  <Badge tone={statusTone(d.key)}>{d.label}</Badge>
                )}
              />
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>People on the platform</CardTitle>
              <CardDescription>
                Active accounts across all gyms.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <BarChart
                caption="Active people by type"
                valueLabel="People"
                data={[
                  {
                    key: "members",
                    label: "Members",
                    value: data.members_active,
                  },
                  {
                    key: "staff",
                    label: "Staff & owners",
                    value: data.staff_active,
                  },
                  {
                    key: "trainers",
                    label: "Trainers",
                    value: data.trainers_active,
                  },
                ]}
              />
            </CardContent>
          </Card>
          <Card className="lg:col-span-2">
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
