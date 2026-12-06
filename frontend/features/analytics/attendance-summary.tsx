"use client";

import { ArrowRight } from "lucide-react";
import Link from "next/link";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useAttendanceToday } from "@/features/attendance/api";

import { fmtAvg, hourLabel, usePeakHours, WEEKDAYS_LONG } from "./api";

/** Dashboard card: today's check-ins (every plan) and, where the plan includes analytics, usual peaks. */
export function AttendanceSummary() {
  const today = useAttendanceToday();
  const peaks = usePeakHours(28);
  if (today.isPending) return <Skeleton className="h-32" />;
  if (today.error || !today.data) return null;
  const busiest = peaks.data?.busiest[0];
  const quiet = peaks.data?.quietest[0];
  return (
    <Card>
      <CardHeader className="flex-row items-start justify-between gap-3">
        <div>
          <CardTitle>Attendance today</CardTitle>
          <CardDescription>{today.data.occupancy_note}</CardDescription>
        </div>
        <Link href="/gym/attendance" className="inline-flex items-center gap-1 whitespace-nowrap text-sm font-medium text-accent-text hover:underline">
          Open <ArrowRight aria-hidden className="size-4" />
        </Link>
      </CardHeader>
      <CardContent>
        <dl className="grid gap-4 sm:grid-cols-4">
          <div>
            <dt className="text-xs text-text-muted">Check-ins</dt>
            <dd className="tabular text-2xl font-bold">{today.data.check_ins}</dd>
          </div>
          <div>
            <dt className="text-xs text-text-muted">In the last hour</dt>
            <dd className="tabular text-2xl font-bold">{today.data.last_hour}</dd>
          </div>
          {peaks.data && (
            <>
              <div>
                <dt className="text-xs text-text-muted">Usually busiest</dt>
                <dd className="text-sm font-semibold">{busiest ? `${WEEKDAYS_LONG[busiest.weekday]} ${hourLabel(busiest.hour)}` : "Not enough data yet"}</dd>
                {busiest && <dd className="text-xs text-text-muted">about {fmtAvg(busiest.avg_present)} in the gym (est.)</dd>}
              </div>
              <div>
                <dt className="text-xs text-text-muted">Usually quiet</dt>
                <dd className="text-sm font-semibold">{quiet ? `${WEEKDAYS_LONG[quiet.weekday]} ${hourLabel(quiet.hour)}` : "Not enough data yet"}</dd>
                <dd>
                  <Link href="/gym/attendance/peak-hours" className="text-xs text-accent-text hover:underline">
                    See peak hours
                  </Link>
                </dd>
              </div>
            </>
          )}
        </dl>
      </CardContent>
    </Card>
  );
}
