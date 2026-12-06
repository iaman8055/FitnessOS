"use client";

import { CalendarPlus } from "lucide-react";
import { useState } from "react";

import { FormField } from "@/components/forms/form-field";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field, Select, Textarea } from "@/components/ui/controls";
import { Dialog } from "@/components/ui/dialog";
import { ApiError } from "@/lib/api/errors";

import { fmtDay, fmtTime, isoDay, SESSION_LABEL, sessionTone, useCreateSession, useUpdateSession, type PtSession } from "./api";

const errorText = (e: unknown) => (e instanceof ApiError ? e.detail : "Something went wrong. Try again.");

/** Sessions grouped by day, with status actions for scheduled ones. */
export function SessionList({ sessions, showTrainer = false, showMember = true, canUpdate = true }: { sessions: PtSession[]; showTrainer?: boolean; showMember?: boolean; canUpdate?: boolean }) {
  const update = useUpdateSession();
  if (sessions.length === 0) return <p className="text-sm text-text-muted">No sessions.</p>;
  const groups = sessions.reduce<Record<string, PtSession[]>>((acc, s) => {
    (acc[fmtDay(s.starts_at)] ??= []).push(s);
    return acc;
  }, {});
  return (
    <div className="space-y-4">
      {update.error && <Alert tone="danger">{errorText(update.error)}</Alert>}
      {Object.entries(groups).map(([day, items]) => (
        <section key={day} className="space-y-2">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-text-muted">{day}</h3>
          <ul className="space-y-2">
            {items.map((s) => (
              <li key={s.id} className="flex flex-wrap items-center gap-3 rounded-md border border-border p-3 text-sm">
                <span className="tabular w-28 font-medium">
                  {fmtTime(s.starts_at)}–{fmtTime(s.ends_at)}
                </span>
                <span className="min-w-0 flex-1">
                  {showMember && <span className="font-medium">{s.member_name}</span>}
                  {showTrainer && <span className="text-text-muted"> with {s.trainer_name}</span>}
                  {s.notes && <span className="block text-xs text-text-muted">{s.notes}</span>}
                </span>
                <Badge tone={sessionTone(s.status)}>{SESSION_LABEL[s.status]}</Badge>
                {canUpdate && s.status === "scheduled" && (
                  <span className="flex gap-1">
                    <Button size="sm" variant="ghost" disabled={update.isPending} onClick={() => update.mutate({ id: s.id, body: { status: "completed" } })}>
                      Done
                    </Button>
                    <Button size="sm" variant="ghost" disabled={update.isPending} onClick={() => update.mutate({ id: s.id, body: { status: "no_show" } })}>
                      No-show
                    </Button>
                    <Button size="sm" variant="ghost" disabled={update.isPending} onClick={() => update.mutate({ id: s.id, body: { status: "cancelled" } })}>
                      Cancel
                    </Button>
                  </span>
                )}
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

export function BookSessionButton({
  members,
  trainers,
  defaultMemberId,
  defaultTrainerId,
}: {
  members: { id: string; name: string }[];
  trainers?: { id: string; name: string }[];
  defaultMemberId?: string;
  defaultTrainerId?: string;
}) {
  const [open, setOpen] = useState(false);
  const create = useCreateSession();
  const close = () => {
    create.reset();
    setOpen(false);
  };
  return (
    <>
      <Button size="sm" onClick={() => setOpen(true)} disabled={members.length === 0}>
        <CalendarPlus aria-hidden /> Book session
      </Button>
      <Dialog open={open} onClose={close} title="Book a PT session">
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            const day = String(f.get("day"));
            const start = new Date(`${day}T${String(f.get("start"))}`);
            const end = new Date(start.getTime() + Number(f.get("minutes")) * 60_000);
            create.mutate(
              {
                member_id: String(f.get("member_id")),
                trainer_gym_user_id: trainers ? String(f.get("trainer_id")) || null : null,
                starts_at: start.toISOString(),
                ends_at: end.toISOString(),
                notes: String(f.get("notes") ?? "").trim() || null,
              },
              { onSuccess: close },
            );
          }}
        >
          {create.error && <Alert tone="danger">{errorText(create.error)}</Alert>}
          <Field label="Member">
            {(id) => (
              <Select id={id} name="member_id" defaultValue={defaultMemberId}>
                {members.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          {trainers && (
            <Field label="Trainer">
              {(id) => (
                <Select id={id} name="trainer_id" defaultValue={defaultTrainerId}>
                  {trainers.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.name}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          )}
          <div className="grid gap-4 sm:grid-cols-3">
            <FormField label="Date" name="day" type="date" required defaultValue={isoDay(new Date())} />
            <FormField label="Start" name="start" type="time" required defaultValue="07:00" />
            <Field label="Length">
              {(id) => (
                <Select id={id} name="minutes" defaultValue="60">
                  <option value="30">30 min</option>
                  <option value="45">45 min</option>
                  <option value="60">60 min</option>
                  <option value="90">90 min</option>
                </Select>
              )}
            </Field>
          </div>
          <Field label="Focus / notes">{(id) => <Textarea id={id} name="notes" maxLength={1000} className="min-h-16" />}</Field>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={close}>
              Cancel
            </Button>
            <Button type="submit" disabled={create.isPending}>
              {create.isPending ? "Booking…" : "Book session"}
            </Button>
          </div>
        </form>
      </Dialog>
    </>
  );
}
