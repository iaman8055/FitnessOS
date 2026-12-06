"use client";

import { Fingerprint } from "lucide-react";
import { useState } from "react";

import { PageHeader, Table, Td, Th } from "@/components/data/data";
import { EmptyState } from "@/components/states/empty-state";
import { ErrorState } from "@/components/states/error-state";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatDateTime } from "@/lib/format";

import { attendanceError, useResolveUnmapped, useUnmapped, type Unmapped } from "./api";
import { AttendanceTabs } from "./attendance-view";
import { MemberSearch, type PickedMember } from "./member-search";

/** Punches from device user numbers that aren't linked to a member yet. Nothing is guessed. */
export function UnmappedView() {
  const { me } = useAuth();
  const canResolve = me?.permissions.includes("attendance.record") ?? false;
  const { data, error, isPending, refetch } = useUnmapped();
  const [resolving, setResolving] = useState<Unmapped | null>(null);
  const ignore = useResolveUnmapped();

  return (
    <div className="space-y-5">
      <PageHeader title="Attendance" description="Device user numbers we couldn't match to a member. Link each one once; its punches become check-ins." />
      <AttendanceTabs />
      {ignore.error && <Alert tone="danger">{attendanceError(ignore.error)}</Alert>}
      {isPending ? (
        <Skeleton className="h-64" />
      ) : error ? (
        <ErrorState error={error} title={attendanceError(error)} onRetry={() => void refetch()} />
      ) : data.length === 0 ? (
        <EmptyState icon={Fingerprint} title="Every punch is matched" description="When a device sends a user number nobody is linked to, it shows up here." />
      ) : (
        <div className="overflow-x-auto rounded-md border border-border">
          <Table>
            <thead>
              <tr>
                <Th>User number</Th>
                <Th>Device</Th>
                <Th className="text-right">Punches</Th>
                <Th>Last seen</Th>
                {canResolve && <Th />}
              </tr>
            </thead>
            <tbody>
              {data.map((u) => (
                <tr key={`${u.device_id}-${u.device_user_ref}`}>
                  <Td className="tabular font-semibold">{u.device_user_ref}</Td>
                  <Td className="text-sm">
                    {u.device_name}
                    <span className="block text-xs text-text-muted">{u.branch_name}</span>
                  </Td>
                  <Td className="tabular text-right">{u.events}</Td>
                  <Td className="text-sm text-text-muted">{formatDateTime(u.last_seen)}</Td>
                  {canResolve && (
                    <Td className="whitespace-nowrap text-right">
                      <Button size="sm" variant="secondary" onClick={() => setResolving(u)}>
                        Link to member
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        disabled={ignore.isPending}
                        onClick={() => ignore.mutate({ device_id: u.device_id, device_user_ref: u.device_user_ref, action: "ignore", scope: "device", consent_confirmed: false })}
                      >
                        Ignore
                      </Button>
                    </Td>
                  )}
                </tr>
              ))}
            </tbody>
          </Table>
        </div>
      )}
      <ResolveDialog key={resolving ? `${resolving.device_id}-${resolving.device_user_ref}` : "none"} item={resolving} onClose={() => setResolving(null)} />
    </div>
  );
}

function ResolveDialog({ item, onClose }: { item: Unmapped | null; onClose: () => void }) {
  const resolve = useResolveUnmapped();
  const [member, setMember] = useState<PickedMember | null>(null);
  const [scope, setScope] = useState<"device" | "gym">("device");
  const [consent, setConsent] = useState(false);
  const close = () => {
    resolve.reset();
    onClose();
  };
  return (
    <Dialog open={item !== null} onClose={close} title={`Link user number ${item?.device_user_ref ?? ""}`} description={`${item?.events ?? 0} punch(es) on ${item?.device_name ?? "the device"} will become check-ins.`}>
      {resolve.data ? (
        <div className="space-y-4">
          <Alert tone="success">Linked. {resolve.data.attendance_created} check-in(s) created.</Alert>
          <div className="flex justify-end">
            <Button onClick={close}>Done</Button>
          </div>
        </div>
      ) : (
        <div className="space-y-4">
          {resolve.error && <Alert tone="danger">{attendanceError(resolve.error)}</Alert>}
          <MemberSearch value={member} onChange={setMember} autoFocus />
          <fieldset className="space-y-2 text-sm">
            <legend className="font-medium">This number belongs to the member on</legend>
            <label className="flex items-center gap-2">
              <input type="radio" name="scope" checked={scope === "device"} onChange={() => setScope("device")} className="size-4 accent-lime-strong" />
              This device only
            </label>
            <label className="flex items-center gap-2">
              <input type="radio" name="scope" checked={scope === "gym"} onChange={() => setScope("gym")} className="size-4 accent-lime-strong" />
              Every device (same user numbers everywhere)
            </label>
          </fieldset>
          <label className="flex items-start gap-2 rounded-md border border-border p-3 text-sm">
            <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} className="mt-0.5 size-4 accent-lime-strong" />
            <span>
              The member agreed to biometric enrolment on the device
              <span className="block text-xs text-text-muted">FitnessOS stores only the user number and punch times, never fingerprints or face data.</span>
            </span>
          </label>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={close}>
              Cancel
            </Button>
            <Button
              disabled={!member || !consent || resolve.isPending}
              onClick={() =>
                item && member && resolve.mutate({ device_id: item.device_id, device_user_ref: item.device_user_ref, action: "map", member_id: member.id, scope, consent_confirmed: consent })
              }
            >
              Link and process
            </Button>
          </div>
        </div>
      )}
    </Dialog>
  );
}
