"use client";

import { CalendarDays, Plus, Users } from "lucide-react";
import { useState, type FormEvent } from "react";

import { PageHeader, Table, Td, Th } from "@/components/data/data";
import { EmptyState } from "@/components/states/empty-state";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field, Select, Textarea } from "@/components/ui/controls";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { MemberSearch, type PickedMember } from "@/features/attendance/member-search";
import { useBranches } from "@/features/gym-settings/api";
import { useAuth } from "@/lib/auth/auth-provider";
import { humanize } from "@/lib/format";

import { communityError, eventWhen, useEventAction, useEvents, useRegisterMember, useRegistrations, useSaveEvent, useSetRegistration, type GymEvent } from "./api";
import { CommunityTabs, LockedOr } from "./feed-view";
import { fromLocalInput, toLocalInput } from "./notices-view";

const STATUS_TONE = { draft: "warning", published: "success", cancelled: "danger" } as const;

export function capacityText(e: GymEvent): string {
  if (e.capacity === null) return `${e.registered} registered`;
  return `${e.registered}/${e.capacity} registered${e.waitlisted ? ` · ${e.waitlisted} waiting` : ""}`;
}

export function EventsView({ surface = "gym" }: { surface?: "gym" | "trainer" }) {
  const { me } = useAuth();
  const manager = me?.permissions.includes("community.manage") ?? false;
  const [past, setPast] = useState(false);
  const { data, error, isPending, refetch } = useEvents("gym", past);
  const [editing, setEditing] = useState<GymEvent | "new" | null>(null);
  const [viewing, setViewing] = useState<GymEvent | null>(null);

  return (
    <div className="space-y-5">
      <PageHeader
        title="Community"
        description="Events members can register for in the app, with capacity and a waitlist."
        actions={
          manager && (
            <Button onClick={() => setEditing("new")}>
              <Plus aria-hidden /> New event
            </Button>
          )
        }
      />
      <CommunityTabs surface={surface} />
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" className="size-4 accent-lime-strong" checked={past} onChange={(e) => setPast(e.target.checked)} />
        Include past events
      </label>
      {isPending ? (
        <Skeleton className="h-48" />
      ) : error ? (
        <LockedOr error={error} title="Couldn't load events" onRetry={() => void refetch()} />
      ) : data.length === 0 ? (
        <EmptyState icon={CalendarDays} title="No events" description="Workshops, group runs, open days: members register in the app." />
      ) : (
        <ul className="grid gap-3 md:grid-cols-2">
          {data.map((e) => (
            <li key={e.id} className="space-y-2 rounded-lg border border-border bg-surface p-4">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <p className="font-semibold">{e.title}</p>
                  <p className="text-sm text-text-muted">{eventWhen(e)}</p>
                  <p className="text-xs text-text-muted">{[e.location, e.branch_name ?? "All branches"].filter(Boolean).join(" · ")}</p>
                </div>
                <Badge tone={STATUS_TONE[e.status]}>{humanize(e.status)}</Badge>
              </div>
              <p className="flex items-center gap-1.5 text-sm">
                <Users aria-hidden className="size-4 text-text-muted" /> {capacityText(e)}
              </p>
              <div className="flex flex-wrap gap-2">
                <Button size="sm" variant="secondary" onClick={() => setViewing(e)}>
                  Registrations
                </Button>
                {manager && e.status !== "cancelled" && (
                  <Button size="sm" variant="ghost" onClick={() => setEditing(e)}>
                    Edit
                  </Button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
      <EventDialog key={editing === "new" ? "new" : (editing?.id ?? "none")} event={editing} onClose={() => setEditing(null)} />
      {viewing && <RegistrationsDialog event={data?.find((x) => x.id === viewing.id) ?? viewing} manager={manager} onClose={() => setViewing(null)} />}
    </div>
  );
}

function EventDialog({ event, onClose }: { event: GymEvent | "new" | null; onClose: () => void }) {
  const save = useSaveEvent();
  const action = useEventAction();
  const branches = useBranches();
  const existing = event && event !== "new" ? event : null;
  const [cancelling, setCancelling] = useState(false);
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const cap = String(f.get("capacity") ?? "").trim();
    const fields = {
      title: String(f.get("title") ?? "").trim(),
      description: String(f.get("description") ?? "").trim() || null,
      location: String(f.get("location") ?? "").trim() || null,
      branch_id: String(f.get("branch_id") ?? "") || null,
      starts_at: fromLocalInput(f.get("starts_at"))!,
      ends_at: fromLocalInput(f.get("ends_at"))!,
      capacity: cap ? Number(cap) : null,
      registration_closes_at: fromLocalInput(f.get("registration_closes_at")),
    };
    const publish = (e.nativeEvent as SubmitEvent).submitter?.getAttribute("value") === "publish";
    if (existing) save.mutate({ id: existing.id, body: fields }, { onSuccess: onClose });
    else save.mutate({ body: { ...fields, publish } }, { onSuccess: onClose });
  };
  const err = save.error ?? action.error;
  return (
    <Dialog open={event !== null} onClose={onClose} title={existing ? "Edit event" : "New event"} className="max-w-xl">
      {cancelling && existing ? (
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            const reason = String(new FormData(e.currentTarget).get("reason") ?? "").trim();
            action.mutate({ id: existing.id, action: "cancel", reason }, { onSuccess: onClose });
          }}
        >
          {action.error && <Alert tone="danger">{communityError(action.error)}</Alert>}
          <p className="text-sm">Registered members will see the event as cancelled with your reason.</p>
          <Field label="Reason">{(id) => <Input id={id} name="reason" required minLength={3} maxLength={200} />}</Field>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={() => setCancelling(false)}>
              Back
            </Button>
            <Button type="submit" variant="destructive" disabled={action.isPending}>
              Cancel event
            </Button>
          </div>
        </form>
      ) : (
        <form onSubmit={submit} className="space-y-4">
          {err && <Alert tone="danger">{communityError(err)}</Alert>}
          <Field label="Title">{(id) => <Input id={id} name="title" required minLength={2} maxLength={120} defaultValue={existing?.title} />}</Field>
          <Field label="Description">{(id) => <Textarea id={id} name="description" rows={3} maxLength={5000} defaultValue={existing?.description ?? ""} />}</Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Starts">{(id) => <Input id={id} name="starts_at" type="datetime-local" required defaultValue={toLocalInput(existing?.starts_at)} />}</Field>
            <Field label="Ends">{(id) => <Input id={id} name="ends_at" type="datetime-local" required defaultValue={toLocalInput(existing?.ends_at)} />}</Field>
            <Field label="Location">{(id) => <Input id={id} name="location" maxLength={200} defaultValue={existing?.location ?? ""} placeholder="Studio 2" />}</Field>
            <Field label="Capacity" hint="Empty = no limit; extra sign-ups go on a waitlist">
              {(id) => <Input id={id} name="capacity" type="number" min={1} max={10000} defaultValue={existing?.capacity ?? ""} />}
            </Field>
            <Field label="Registration closes (optional)">
              {(id) => <Input id={id} name="registration_closes_at" type="datetime-local" defaultValue={toLocalInput(existing?.registration_closes_at)} />}
            </Field>
            {(branches.data?.length ?? 0) > 1 && (
              <Field label="Branch">
                {(id) => (
                  <Select id={id} name="branch_id" defaultValue={existing?.branch_id ?? ""}>
                    <option value="">All branches</option>
                    {branches.data?.map((b) => (
                      <option key={b.id} value={b.id}>
                        {b.name}
                      </option>
                    ))}
                  </Select>
                )}
              </Field>
            )}
          </div>
          <div className="flex flex-wrap justify-end gap-2">
            {existing && (
              <Button type="button" variant="ghost" className="mr-auto text-danger" onClick={() => setCancelling(true)}>
                Cancel event
              </Button>
            )}
            {existing?.status === "draft" && (
              <Button type="button" variant="secondary" disabled={action.isPending} onClick={() => action.mutate({ id: existing.id, action: "publish" }, { onSuccess: onClose })}>
                Publish
              </Button>
            )}
            {existing ? (
              <Button type="submit" disabled={save.isPending}>
                Save
              </Button>
            ) : (
              <>
                <Button type="submit" variant="secondary" value="draft" disabled={save.isPending}>
                  Save draft
                </Button>
                <Button type="submit" value="publish" disabled={save.isPending}>
                  Publish
                </Button>
              </>
            )}
          </div>
        </form>
      )}
    </Dialog>
  );
}

function RegistrationsDialog({ event, manager, onClose }: { event: GymEvent; manager: boolean; onClose: () => void }) {
  const { data, isPending } = useRegistrations(event.id);
  const set = useSetRegistration();
  const register = useRegisterMember();
  const [member, setMember] = useState<PickedMember | null>(null);
  const active = (data ?? []).filter((r) => r.status !== "cancelled");
  return (
    <Dialog open onClose={onClose} title={event.title} description={`${eventWhen(event)} · ${capacityText(event)}`} className="max-w-2xl">
      <div className="space-y-4">
        {(set.error || register.error) && <Alert tone="danger">{communityError(set.error ?? register.error)}</Alert>}
        {event.status === "published" && (
          <div className="space-y-2 rounded-md border border-border p-3">
            <p className="text-sm font-medium">Register a member</p>
            <MemberSearch value={member} onChange={setMember} />
            {member && (
              <div className="flex justify-end">
                <Button size="sm" disabled={register.isPending} onClick={() => register.mutate({ eventId: event.id, memberId: member.id }, { onSuccess: () => setMember(null) })}>
                  Register {member.name}
                </Button>
              </div>
            )}
          </div>
        )}
        {isPending ? (
          <Skeleton className="h-32" />
        ) : active.length === 0 ? (
          <p className="text-sm text-text-muted">Nobody has registered yet.</p>
        ) : (
          <Table>
            <thead>
              <tr>
                <Th>Member</Th>
                <Th>Status</Th>
                <Th />
              </tr>
            </thead>
            <tbody>
              {active.map((r) => (
                <tr key={r.id}>
                  <Td>
                    {r.member_name}
                    <span className="block text-xs text-text-muted">{r.member_code}</span>
                  </Td>
                  <Td>
                    <Badge tone={r.status === "attended" ? "success" : r.status === "waitlisted" ? "warning" : "info"}>{humanize(r.status)}</Badge>
                  </Td>
                  <Td className="whitespace-nowrap text-right">
                    {r.status === "registered" && (
                      <Button size="sm" variant="secondary" disabled={set.isPending} onClick={() => set.mutate({ eventId: event.id, id: r.id, status: "attended" })}>
                        Mark attended
                      </Button>
                    )}
                    {manager && r.status !== "attended" && (
                      <Button size="sm" variant="ghost" disabled={set.isPending} onClick={() => set.mutate({ eventId: event.id, id: r.id, status: "cancelled" })}>
                        Remove
                      </Button>
                    )}
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
        <p className="text-xs text-text-muted">When someone cancels, the first person on the waitlist is moved up automatically.</p>
      </div>
    </Dialog>
  );
}
