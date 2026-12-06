"use client";

import { LogIn } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatDate } from "@/lib/format";

import { isoToday, timeOf, useAttendance, useEnrollments } from "./api";
import { CheckInDialog } from "./attendance-view";

function daysAgo(n: number): string {
  const d = new Date();
  d.setDate(d.getDate() - n);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** Last 30 days of visits for one member, front-desk check-in and device enrolments. */
export function MemberAttendanceCard({ member }: { member: { id: string; name: string; code: string } }) {
  const { me } = useAuth();
  const can = (k: string) => me?.permissions.includes(k) ?? false;
  const visits = useAttendance({ from: daysAgo(30), to: isoToday(), memberId: member.id, page: 1 });
  const enrolments = useEnrollments({ memberId: member.id }, can("attendance.read"));
  const [checkIn, setCheckIn] = useState(false);

  return (
    <Card>
      <CardHeader className="flex-row items-start justify-between gap-2">
        <div>
          <CardTitle>Attendance</CardTitle>
          <CardDescription>{visits.data ? `${visits.data.total} visit(s) in the last 30 days` : "Last 30 days"}</CardDescription>
        </div>
        {can("attendance.record") && (
          <Button size="sm" variant="secondary" onClick={() => setCheckIn(true)}>
            <LogIn aria-hidden /> Check in
          </Button>
        )}
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        {visits.isPending ? (
          <Skeleton className="h-16" />
        ) : visits.data && visits.data.items.length > 0 ? (
          <ul className="space-y-1">
            {visits.data.items.slice(0, 6).map((v) => (
              <li key={v.id} className="flex justify-between gap-2">
                <span>{formatDate(v.local_date)}</span>
                <span className="tabular text-text-muted">
                  {timeOf(v.check_in_at)}
                  {v.check_out_at && `–${timeOf(v.check_out_at)}`} · {v.source === "device" ? "device" : "front desk"}
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-text-muted">No visits in the last 30 days.</p>
        )}
        {enrolments.data && enrolments.data.length > 0 && (
          <p className="text-xs text-text-muted">
            Device user number{enrolments.data.length > 1 ? "s" : ""}:{" "}
            {enrolments.data.map((e) => `${e.device_user_ref}${e.device_name ? ` (${e.device_name})` : " (all devices)"}`).join(", ")}
          </p>
        )}
      </CardContent>
      <CheckInDialog open={checkIn} onClose={() => setCheckIn(false)} member={member} />
    </Card>
  );
}
