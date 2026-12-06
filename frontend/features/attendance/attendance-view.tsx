"use client";

import { AlertTriangle, Ban, Fingerprint, LogIn, UserCheck, Users } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";

import { PageHeader, Pagination, StatCard, Table, Td, Th } from "@/components/data/data";
import { FormField } from "@/components/forms/form-field";
import { EmptyState } from "@/components/states/empty-state";
import { ErrorState } from "@/components/states/error-state";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field, Select } from "@/components/ui/controls";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useBranches } from "@/features/gym-settings/api";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatDate, humanize, statusTone } from "@/lib/format";
import { cn } from "@/lib/utils";

import { attendanceError, isoToday, timeOf, useAttendance, useAttendanceToday, useCheckIn, useVoidCheckIn, type AttendanceRow } from "./api";
import { MemberSearch, type PickedMember } from "./member-search";

export function AttendanceTabs() {
  const pathname = usePathname();
  const { me } = useAuth();
  const can = (k: string) => me?.permissions.includes(k) ?? false;
  const tabs = [
    { href: "/gym/attendance", label: "Check-ins", show: true },
    { href: "/gym/attendance/peak-hours", label: "Peak hours", show: can("attendance.read") },
    { href: "/gym/attendance/unmapped", label: "Unknown device users", show: can("attendance.read") },
    { href: "/gym/attendance/devices", label: "Devices", show: can("devices.manage") },
  ];
  return (
    <nav aria-label="Attendance" className="flex gap-1 overflow-x-auto border-b border-border">
      {tabs
        .filter((t) => t.show)
        .map((t) => (
          <Link
            key={t.href}
            href={t.href}
            aria-current={pathname === t.href ? "page" : undefined}
            className={cn(
              "whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium",
              pathname === t.href ? "border-lime-strong text-text" : "border-transparent text-text-muted hover:text-text",
            )}
          >
            {t.label}
          </Link>
        ))}
    </nav>
  );
}

export function AttendanceView() {
  const { me } = useAuth();
  const canRecord = me?.permissions.includes("attendance.record") ?? false;
  const today = useAttendanceToday();
  const branches = useBranches();
  const [day, setDay] = useState(isoToday());
  const [branchId, setBranchId] = useState("");
  const [source, setSource] = useState<"" | "device" | "manual">("");
  const [showVoided, setShowVoided] = useState(false);
  const [page, setPage] = useState(1);
  const list = useAttendance({ from: day, to: day, branchId: branchId || undefined, source: source || undefined, includeVoided: showVoided, page }, day === isoToday());
  const [checkIn, setCheckIn] = useState(false);
  const [voiding, setVoiding] = useState<AttendanceRow | null>(null);

  return (
    <div className="space-y-5">
      <PageHeader
        title="Attendance"
        description="Check-ins from biometric devices and the front desk."
        actions={
          canRecord && (
            <Button onClick={() => setCheckIn(true)}>
              <LogIn aria-hidden /> Check in a member
            </Button>
          )
        }
      />
      <AttendanceTabs />

      {today.data && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard label="Check-ins today" value={today.data.check_ins} icon={UserCheck} hint={`${today.data.last_hour} in the last hour`} />
            <StatCard label="Members today" value={today.data.unique_members} icon={Users} />
            <StatCard
              label="Unknown device users"
              value={today.data.unmapped_refs}
              icon={Fingerprint}
              hint={today.data.unmapped_refs ? <Link href="/gym/attendance/unmapped" className="text-accent-text hover:underline">Resolve</Link> : "All punches matched"}
            />
            <StatCard label="Devices offline" value={today.data.devices_offline} icon={AlertTriangle} hint="Not seen in 10 minutes" />
          </div>
          <p className="text-xs text-text-muted">{today.data.occupancy_note}</p>
        </>
      )}

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
        <Input type="date" aria-label="Date" className="sm:w-44" value={day} max={isoToday()} onChange={(e) => { setDay(e.target.value || isoToday()); setPage(1); }} />
        {(branches.data?.length ?? 0) > 1 && (
          <Select aria-label="Branch" className="sm:w-48" value={branchId} onChange={(e) => { setBranchId(e.target.value); setPage(1); }}>
            <option value="">All branches</option>
            {branches.data?.map((b) => (
              <option key={b.id} value={b.id}>
                {b.name}
              </option>
            ))}
          </Select>
        )}
        <Select aria-label="Source" className="sm:w-40" value={source} onChange={(e) => { setSource(e.target.value as typeof source); setPage(1); }}>
          <option value="">All sources</option>
          <option value="device">Devices</option>
          <option value="manual">Front desk</option>
        </Select>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" className="size-4 accent-lime-strong" checked={showVoided} onChange={(e) => setShowVoided(e.target.checked)} />
          Show voided
        </label>
      </div>

      {list.isPending ? (
        <Skeleton className="h-72" />
      ) : list.error ? (
        <ErrorState error={list.error} title="Couldn't load check-ins" onRetry={() => void list.refetch()} />
      ) : list.data.items.length === 0 ? (
        <EmptyState icon={UserCheck} title="No check-ins" description={day === isoToday() ? "Check-ins appear here as members arrive." : `Nobody checked in on ${formatDate(day)}.`} />
      ) : (
        <>
          <div className="overflow-x-auto rounded-md border border-border">
            <Table>
              <thead>
                <tr>
                  <Th>Time</Th>
                  <Th>Member</Th>
                  <Th>Membership</Th>
                  <Th>Branch</Th>
                  <Th>Source</Th>
                  {canRecord && <Th />}
                </tr>
              </thead>
              <tbody>
                {list.data.items.map((r) => (
                  <tr key={r.id} className={cn(r.voided_at && "opacity-60")}>
                    <Td className="tabular whitespace-nowrap">
                      {timeOf(r.check_in_at)}
                      {r.check_out_at && <span className="text-text-muted"> – {timeOf(r.check_out_at)}</span>}
                    </Td>
                    <Td>
                      <Link href={`/gym/members/${r.member_id}`} className="font-medium hover:underline">
                        {r.member_name}
                      </Link>
                      <span className="block text-xs text-text-muted">{r.member_code}</span>
                    </Td>
                    <Td>{r.membership_status ? <Badge tone={statusTone(r.membership_status)}>{humanize(r.membership_status)}</Badge> : <Badge tone="neutral">None</Badge>}</Td>
                    <Td className="text-sm">{r.branch_name}</Td>
                    <Td className="text-sm">
                      {r.source === "device" ? `${r.device_name ?? "Device"}${r.punches > 1 ? ` · ${r.punches} punches` : ""}` : "Front desk"}
                      {r.voided_at && <span className="block text-xs text-danger">Voided: {r.void_reason}</span>}
                    </Td>
                    {canRecord && (
                      <Td className="text-right">
                        {!r.voided_at && (
                          <Button size="icon" variant="ghost" aria-label={`Void check-in for ${r.member_name}`} onClick={() => setVoiding(r)}>
                            <Ban />
                          </Button>
                        )}
                      </Td>
                    )}
                  </tr>
                ))}
              </tbody>
            </Table>
          </div>
          <Pagination page={page} pageSize={list.data.page_size} total={list.data.total} onPage={setPage} />
        </>
      )}
      <CheckInDialog open={checkIn} onClose={() => setCheckIn(false)} />
      <VoidDialog row={voiding} onClose={() => setVoiding(null)} />
    </div>
  );
}

export function CheckInDialog({ open, onClose, member: preset }: { open: boolean; onClose: () => void; member?: PickedMember }) {
  const checkIn = useCheckIn();
  const branches = useBranches();
  const [member, setMember] = useState<PickedMember | null>(preset ?? null);
  const [branchId, setBranchId] = useState("");
  const close = () => {
    checkIn.reset();
    if (!preset) setMember(null);
    onClose();
  };
  const done = checkIn.data;
  return (
    <Dialog open={open} onClose={close} title="Check in a member" description="For members without a device enrolment, or when a device is down.">
      {done ? (
        <div className="space-y-4">
          <Alert tone={done.warning ? "danger" : "success"}>
            {done.record.member_name} checked in at {timeOf(done.record.check_in_at)}.{done.warning && ` ${done.warning}`}
          </Alert>
          <div className="flex justify-end gap-2">
            {!preset && (
              <Button variant="secondary" onClick={() => { checkIn.reset(); setMember(null); }}>
                Check in another
              </Button>
            )}
            <Button onClick={close}>Done</Button>
          </div>
        </div>
      ) : (
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (!member) return;
            const note = String(new FormData(e.currentTarget).get("note") ?? "").trim();
            checkIn.mutate({ member_id: member.id, branch_id: branchId || null, note: note || null });
          }}
        >
          {checkIn.error && <Alert tone="danger">{attendanceError(checkIn.error)}</Alert>}
          <MemberSearch value={member} onChange={setMember} autoFocus={!preset} />
          {(branches.data?.length ?? 0) > 1 && (
            <Field label="Branch" hint="Defaults to the member's home branch">
              {(id) => (
                <Select id={id} value={branchId} onChange={(e) => setBranchId(e.target.value)}>
                  <option value="">Home branch</option>
                  {branches.data?.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.name}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          )}
          <FormField label="Note (optional)" name="note" maxLength={200} />
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={close}>
              Cancel
            </Button>
            <Button type="submit" disabled={!member || checkIn.isPending}>
              <LogIn aria-hidden /> Check in
            </Button>
          </div>
        </form>
      )}
    </Dialog>
  );
}

function VoidDialog({ row, onClose }: { row: AttendanceRow | null; onClose: () => void }) {
  const v = useVoidCheckIn();
  return (
    <Dialog open={row !== null} onClose={() => { v.reset(); onClose(); }} title="Void check-in" description="The visit stays in the history, marked as voided.">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (!row) return;
          const reason = String(new FormData(e.currentTarget).get("reason") ?? "").trim();
          v.mutate({ id: row.id, reason }, { onSuccess: () => { v.reset(); onClose(); } });
        }}
      >
        {v.error && <Alert tone="danger">{attendanceError(v.error)}</Alert>}
        <p className="text-sm">
          {row?.member_name} at {row ? timeOf(row.check_in_at) : ""}
        </p>
        <FormField label="Reason" name="reason" required minLength={3} maxLength={200} placeholder="Checked in the wrong member" />
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" variant="destructive" disabled={v.isPending}>
            Void
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
