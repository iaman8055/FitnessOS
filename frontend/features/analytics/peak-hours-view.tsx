"use client";

import { BarChart3, CalendarDays, Clock, Moon, Users } from "lucide-react";
import { useState } from "react";

import { PageHeader, StatCard } from "@/components/data/data";
import { EmptyState } from "@/components/states/empty-state";
import { ErrorState } from "@/components/states/error-state";
import { Alert } from "@/components/ui/alert";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Select } from "@/components/ui/controls";
import { Skeleton } from "@/components/ui/skeleton";
import { AttendanceTabs } from "@/features/attendance/attendance-view";
import { useBranches } from "@/features/gym-settings/api";
import { ApiError } from "@/lib/api/errors";
import { formatDate, formatRelative } from "@/lib/format";
import { cn } from "@/lib/utils";

import { analyticsError, fmtAvg, hourLabel, hourRange, RANGES, usePeakHours, WEEKDAYS, WEEKDAYS_LONG, type PeakHours, type RangeDays } from "./api";
import { BarChart } from "./bar-chart";
import { PeakHeatmap, type Metric } from "./heatmap";

export function PeakHoursView() {
  const branches = useBranches();
  const [days, setDays] = useState<RangeDays>(28);
  const [branchId, setBranchId] = useState("");
  const [metric, setMetric] = useState<Metric>("avg_present");
  const { data, error, isPending, refetch } = usePeakHours(days, branchId || undefined);

  return (
    <div className="space-y-5">
      <PageHeader title="Attendance" description="When members come in: busy hours, quiet hours and how today compares." />
      <AttendanceTabs />

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
        <Select aria-label="Date range" className="sm:w-44" value={days} onChange={(e) => setDays(Number(e.target.value) as RangeDays)}>
          {RANGES.map((r) => (
            <option key={r.days} value={r.days}>
              {r.label}
            </option>
          ))}
        </Select>
        {(branches.data?.length ?? 0) > 1 && (
          <Select aria-label="Branch" className="sm:w-48" value={branchId} onChange={(e) => setBranchId(e.target.value)}>
            <option value="">All branches</option>
            {branches.data?.map((b) => (
              <option key={b.id} value={b.id}>
                {b.name}
              </option>
            ))}
          </Select>
        )}
        <div role="radiogroup" aria-label="Measure" className="inline-flex rounded-md border border-border p-0.5 text-sm">
          {(
            [
              ["avg_present", "In the gym (est.)"],
              ["avg_check_ins", "Check-ins"],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              role="radio"
              aria-checked={metric === key}
              onClick={() => setMetric(key)}
              className={cn("rounded px-3 py-1.5 font-medium", metric === key ? "bg-primary text-primary-foreground" : "text-text-muted hover:text-text")}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {isPending ? (
        <div className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {Array.from({ length: 4 }, (_, i) => (
              <Skeleton key={i} className="h-28" />
            ))}
          </div>
          <Skeleton className="h-72" />
        </div>
      ) : error ? (
        error instanceof ApiError && error.isFeatureLocked ? (
          <Alert tone="danger">{analyticsError(error)}</Alert>
        ) : (
          <ErrorState error={error} title={analyticsError(error)} onRetry={() => void refetch()} />
        )
      ) : data.check_ins === 0 && data.today.every((h) => h.check_ins === 0) ? (
        <EmptyState icon={BarChart3} title="No check-ins yet" description="Peak hours appear once members check in, from a device or the front desk." />
      ) : (
        <Insights data={data} metric={metric} />
      )}
    </div>
  );
}

function Insights({ data, metric }: { data: PeakHours; metric: Metric }) {
  const busiest = data.busiest[0];
  const quiet = data.quietest[0];
  const busiestDay = [...data.by_weekday].filter((d) => d.days > 0).sort((a, b) => b.avg_check_ins - a.avg_check_ins)[0];
  const nowHour = Number(new Intl.DateTimeFormat("en-GB", { hour: "numeric", hourCycle: "h23", timeZone: data.timezone }).format(new Date()));
  const todayWd = (new Date(`${data.today_date}T00:00:00Z`).getUTCDay() + 6) % 7;
  const todayCheckIns = data.today.reduce((n, h) => n + h.check_ins, 0);
  const metricKey = metric === "avg_present" ? "avg_present" : "avg_check_ins";
  const metricLabel = metric === "avg_present" ? "In the gym (est.)" : "Check-ins";

  return (
    <div className="space-y-5">
      {!data.sufficient && <Alert tone="danger">Only {data.days_observed} day(s) of check-ins in this range. Patterns get reliable after about two weeks.</Alert>}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard label="Check-ins per day" value={fmtAvg(data.avg_daily_check_ins)} icon={CalendarDays} hint={`${data.check_ins} over ${data.days_observed} day(s)`} />
        <StatCard label="Members who visited" value={data.unique_members} icon={Users} hint={`${formatDate(data.start)} – ${formatDate(data.end)}`} />
        <StatCard
          label="Usually busiest"
          value={busiest ? hourLabel(busiest.hour) : "—"}
          icon={Clock}
          hint={busiest ? `${WEEKDAYS_LONG[busiest.weekday]} · about ${fmtAvg(busiest.avg_present)} in the gym` : "Not enough data yet"}
        />
        <StatCard
          label="Usually quiet"
          value={quiet ? hourLabel(quiet.hour) : "—"}
          icon={Moon}
          hint={quiet ? `${WEEKDAYS_LONG[quiet.weekday]} · ${data.opening_hours_known ? "within opening hours" : "among active hours"}` : "Not enough data yet"}
        />
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Weekly pattern</CardTitle>
          <CardDescription>
            Average {metric === "avg_present" ? "members in the gym (estimated)" : "check-ins"} per hour, {formatDate(data.start)} – {formatDate(data.end)}. Times in {data.timezone}.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <PeakHeatmap cells={data.heatmap} metric={metric} openingHoursKnown={data.opening_hours_known} />
        </CardContent>
      </Card>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Today so far</CardTitle>
            <CardDescription>
              {todayCheckIns} check-in(s) on {formatDate(data.today_date)} against a usual {WEEKDAYS_LONG[todayWd]}.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <BarChart
              title="Members in the gym today by hour compared with a usual day"
              valueLabel="Usual (est.)"
              overlayLabel="Today (est.)"
              data={visibleHours(data).map((h) => {
                const t = data.today[h]!;
                return { key: String(h), label: hourRange(h), tick: h % 3 === 0 ? hourLabel(h, true) : undefined, value: t.usual_present, overlay: h <= nowHour ? t.present : null };
              })}
            />
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>By day of week</CardTitle>
            <CardDescription>{busiestDay ? `${WEEKDAYS_LONG[busiestDay.weekday]} is usually the busiest day.` : "Average check-ins per day."}</CardDescription>
          </CardHeader>
          <CardContent>
            <BarChart
              title="Average check-ins by day of week"
              valueLabel="Avg check-ins"
              data={data.by_weekday.map((d) => ({ key: String(d.weekday), label: `${WEEKDAYS_LONG[d.weekday]} (${d.days} day(s))`, tick: WEEKDAYS[d.weekday], value: d.avg_check_ins }))}
            />
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>By hour of day</CardTitle>
            <CardDescription>{metricLabel}, averaged over every day in the range.</CardDescription>
          </CardHeader>
          <CardContent>
            <BarChart
              title={`Average ${metricLabel.toLowerCase()} by hour of day`}
              valueLabel={`Avg ${metricLabel.toLowerCase()}`}
              data={visibleHours(data).map((h) => ({ key: String(h), label: hourRange(h), tick: h % 3 === 0 ? hourLabel(h, true) : undefined, value: data.by_hour[h]![metricKey] }))}
            />
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Daily check-ins</CardTitle>
            <CardDescription>Every day in the range, oldest first.</CardDescription>
          </CardHeader>
          <CardContent>
            <BarChart
              title="Check-ins per day"
              valueLabel="Check-ins"
              format={(v) => Math.round(v).toString()}
              data={data.daily.map((d, i) => ({
                key: d.date,
                label: `${formatDate(d.date)} · ${d.unique_members} member(s)`,
                tick: i === 0 || i === data.daily.length - 1 ? formatDate(d.date).replace(/\s\d{4}$/, "") : undefined,
                value: d.check_ins,
              }))}
            />
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>How these numbers work</CardTitle>
        </CardHeader>
        <CardContent>
          <ul className="list-disc space-y-1 pl-5 text-sm text-text-muted">
            {data.notes.map((n) => (
              <li key={n}>{n}</li>
            ))}
            {data.estimate.avg_measured_minutes !== null && <li>Visits with an exit punch lasted {data.estimate.avg_measured_minutes} minutes on average.</li>}
            <li>Today is left out of the averages and shown on its own.</li>
            {data.computed_at && <li>Updated {formatRelative(data.computed_at)}. New check-ins show up within a few minutes.</li>}
          </ul>
        </CardContent>
      </Card>
    </div>
  );
}

function visibleHours(data: PeakHours): number[] {
  const used = data.heatmap.filter((c) => c.open || c.avg_check_ins > 0).map((c) => c.hour);
  data.today.forEach((t) => t.check_ins > 0 && used.push(t.hour));
  if (used.length === 0) return Array.from({ length: 18 }, (_, i) => i + 5);
  const lo = Math.min(...used);
  const hi = Math.max(...used);
  return Array.from({ length: hi - lo + 1 }, (_, i) => lo + i);
}
