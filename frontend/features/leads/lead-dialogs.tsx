"use client";

import { Plus } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Field, Select, Textarea } from "@/components/ui/controls";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { fromLocalInput, toLocalInput } from "@/features/community/notices-view";
import { useBranches } from "@/features/gym-settings/api";
import { useMembershipPlans } from "@/features/members/api";
import { ApiError } from "@/lib/api/errors";
import { useAuth } from "@/lib/auth/auth-provider";
import { cn } from "@/lib/utils";

import {
  CHANNEL_LABEL,
  EDITABLE,
  LOST_REASONS,
  SOURCE_LABEL,
  STATUS_LABEL,
  leadError,
  localInputAt,
  useAddFollowup,
  useAssignees,
  useCompleteFollowup,
  useCreateLead,
  useUpdateLead,
  type Channel,
  type EditableStatus,
  type Followup,
  type LeadDetail,
  type LeadSource,
} from "./api";

const TABS = [
  { href: "/gym/leads", label: "Pipeline" },
  { href: "/gym/leads/list", label: "All enquiries" },
  { href: "/gym/leads/followups", label: "Follow-ups" },
  { href: "/gym/leads/inbox", label: "WhatsApp inbox", perm: "whatsapp.send" },
  { href: "/gym/leads/whatsapp", label: "WhatsApp setup", perm: "whatsapp.send" },
];

export function LeadsTabs() {
  const pathname = usePathname();
  const { me } = useAuth();
  return (
    <nav aria-label="Enquiries" className="flex gap-1 overflow-x-auto border-b border-border">
      {TABS.filter((t) => !t.perm || me?.permissions.includes(t.perm)).map((t) => (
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

const str = (f: FormData, k: string) => String(f.get(k) ?? "").trim();
const orNull = (v: string) => (v === "" ? null : v);

/** "New enquiry" button + dialog; opens the new lead's page when saved. */
export function NewLeadButton() {
  const { me } = useAuth();
  const [open, setOpen] = useState(false);
  if (!me?.permissions.includes("leads.manage")) return null;
  return (
    <>
      <Button onClick={() => setOpen(true)}>
        <Plus aria-hidden /> New enquiry
      </Button>
      {open && <LeadFormDialog onClose={() => setOpen(false)} />}
    </>
  );
}

/** Create (no ``lead``) or edit an enquiry's details. Status has its own controls. */
export function LeadFormDialog({ lead, onClose }: { lead?: LeadDetail; onClose: () => void }) {
  const router = useRouter();
  const create = useCreateLead();
  const update = useUpdateLead(lead?.id ?? "");
  const branches = useBranches();
  const plans = useMembershipPlans();
  const assignees = useAssignees();
  const { me } = useAuth();
  const [duplicateOk, setDuplicateOk] = useState(false);
  const mutation = lead ? update : create;
  const dupCode = mutation.error instanceof ApiError ? mutation.error.code : null;

  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const common = {
      phone: orNull(str(f, "phone")),
      email: orNull(str(f, "email")),
      source: str(f, "source") as LeadSource,
      interest: orNull(str(f, "interest")),
      preferred_duration: orNull(str(f, "preferred_duration")),
      interested_plan_id: orNull(str(f, "interested_plan_id")),
      branch_id: orNull(str(f, "branch_id")),
      assigned_to: orNull(str(f, "assigned_to")),
    };
    if (lead) {
      update.mutate({ ...common, name: str(f, "name") }, { onSuccess: onClose });
    } else {
      create.mutate(
        {
          ...common,
          name: str(f, "name"),
          note: orNull(str(f, "note")),
          first_followup_at: fromLocalInput(f.get("first_followup_at")),
          whatsapp_opt_in: f.get("whatsapp_opt_in") === "on",
          allow_duplicate: duplicateOk,
        },
        {
          onSuccess: (d) => {
            onClose();
            router.push(`/gym/leads/${d.id}`);
          },
        },
      );
    }
  };

  return (
    <Dialog open onClose={onClose} title={lead ? "Edit enquiry" : "New enquiry"} description={lead ? undefined : "A phone number or an email is enough to start."} className="max-w-2xl">
      <form onSubmit={submit} className="space-y-4">
        {mutation.error && <Alert tone="danger">{leadError(mutation.error)}</Alert>}
        {!lead && (dupCode === "DUPLICATE_LEAD" || dupCode === "EXISTING_MEMBER") && (
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" className="size-4 accent-lime-strong" checked={duplicateOk} onChange={(e) => setDuplicateOk(e.target.checked)} />
            Save as a new enquiry anyway
          </label>
        )}
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Name">{(id) => <Input id={id} name="name" required maxLength={120} defaultValue={lead?.name} autoFocus />}</Field>
          <Field label="Phone">{(id) => <Input id={id} name="phone" type="tel" maxLength={20} defaultValue={lead?.phone ?? ""} placeholder="98765 43210" />}</Field>
          <Field label="Email">{(id) => <Input id={id} name="email" type="email" maxLength={254} defaultValue={lead?.email ?? ""} />}</Field>
          <Field label="How did they find us?">
            {(id) => (
              <Select id={id} name="source" defaultValue={lead?.source ?? "walk_in"}>
                {Object.entries(SOURCE_LABEL).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Interested in">{(id) => <Input id={id} name="interest" maxLength={200} defaultValue={lead?.interest ?? ""} placeholder="Weight loss, personal training…" />}</Field>
          <Field label="Preferred duration">{(id) => <Input id={id} name="preferred_duration" maxLength={40} defaultValue={lead?.preferred_duration ?? ""} placeholder="3 months" />}</Field>
          <Field label="Plan they asked about">
            {(id) => (
              <Select id={id} name="interested_plan_id" defaultValue={lead?.interested_plan_id ?? ""}>
                <option value="">Not decided</option>
                {plans.data?.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Owner">
            {(id) => (
              <Select id={id} name="assigned_to" defaultValue={lead?.assigned_to ?? me?.gym?.gym_user_id ?? ""}>
                <option value="">Unassigned</option>
                {assignees.data?.map((a) => (
                  <option key={a.gym_user_id} value={a.gym_user_id}>
                    {a.name}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          {(branches.data?.length ?? 0) > 1 && (
            <Field label="Branch">
              {(id) => (
                <Select id={id} name="branch_id" defaultValue={lead?.branch_id ?? ""}>
                  <option value="">Any branch</option>
                  {branches.data?.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.name}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          )}
          {!lead && <Field label="First follow-up">{(id) => <Input id={id} name="first_followup_at" type="datetime-local" defaultValue={localInputAt(1)} />}</Field>}
        </div>
        {!lead && (
          <>
            <Field label="Notes (optional)">{(id) => <Textarea id={id} name="note" rows={2} maxLength={1000} placeholder="Wants evening batches, knee injury last year…" />}</Field>
            <label className="flex items-start gap-2 text-sm">
              <input type="checkbox" name="whatsapp_opt_in" className="mt-0.5 size-4 accent-lime-strong" />
              <span>
                They agreed to receive WhatsApp messages from the gym
                <span className="block text-xs text-text-muted">Needed before you can send them a template message first.</span>
              </span>
            </label>
          </>
        )}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={mutation.isPending}>
            {lead ? "Save" : "Add enquiry"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function ChannelSelect({ id, defaultValue = "call" }: { id: string; defaultValue?: Channel }) {
  return (
    <Select id={id} name="channel" defaultValue={defaultValue}>
      {Object.entries(CHANNEL_LABEL).map(([k, v]) => (
        <option key={k} value={k}>
          {v}
        </option>
      ))}
    </Select>
  );
}

export function FollowupDialog({ leadId, onClose }: { leadId: string; onClose: () => void }) {
  const add = useAddFollowup(leadId);
  const assignees = useAssignees();
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    add.mutate(
      { due_at: fromLocalInput(f.get("due_at"))!, channel: str(f, "channel") as Channel, note: orNull(str(f, "note")), assigned_to: orNull(str(f, "assigned_to")) },
      { onSuccess: onClose },
    );
  };
  return (
    <Dialog open onClose={onClose} title="Schedule a follow-up">
      <form onSubmit={submit} className="space-y-4">
        {add.error && <Alert tone="danger">{leadError(add.error)}</Alert>}
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="When">{(id) => <Input id={id} name="due_at" type="datetime-local" required defaultValue={localInputAt(1)} />}</Field>
          <Field label="How">{(id) => <ChannelSelect id={id} />}</Field>
        </div>
        <Field label="Who (default: the enquiry's owner)">
          {(id) => (
            <Select id={id} name="assigned_to" defaultValue="">
              <option value="">Enquiry owner</option>
              {assignees.data?.map((a) => (
                <option key={a.gym_user_id} value={a.gym_user_id}>
                  {a.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="Note (optional)">{(id) => <Input id={id} name="note" maxLength={500} placeholder="Share the student offer" />}</Field>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={add.isPending}>
            Schedule
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

/** Log the outcome, optionally move the enquiry along and book the next touch. */
export function CompleteFollowupDialog({ followup, onClose }: { followup: Pick<Followup, "id" | "lead_id" | "lead_name" | "lead_status" | "channel" | "note">; onClose: () => void }) {
  const complete = useCompleteFollowup();
  const [status, setStatus] = useState<EditableStatus | "">("");
  const [next, setNext] = useState(true);
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    complete.mutate(
      {
        leadId: followup.lead_id,
        id: followup.id,
        body: {
          outcome: str(f, "outcome"),
          status: status || null,
          lost_reason: status === "lost" ? str(f, "lost_reason") : null,
          next_followup: next && status !== "lost" ? { due_at: fromLocalInput(f.get("next_at"))!, channel: str(f, "channel") as Channel, note: null, assigned_to: null } : null,
        },
      },
      { onSuccess: onClose },
    );
  };
  return (
    <Dialog open onClose={onClose} title={`Follow-up with ${followup.lead_name}`} description={`${CHANNEL_LABEL[followup.channel]}${followup.note ? ` · ${followup.note}` : ""}`}>
      <form onSubmit={submit} className="space-y-4">
        {complete.error && <Alert tone="danger">{leadError(complete.error)}</Alert>}
        <Field label="What happened?">{(id) => <Textarea id={id} name="outcome" required rows={2} maxLength={500} placeholder="Called, will visit Saturday morning" autoFocus />}</Field>
        <Field label="Move the enquiry to">
          {(id) => (
            <Select id={id} value={status} onChange={(e) => setStatus(e.target.value as EditableStatus | "")}>
              <option value="">{followup.lead_status === "new" ? "Contacted (automatic)" : "Keep current status"}</option>
              {EDITABLE.filter((s) => s !== followup.lead_status).map((s) => (
                <option key={s} value={s}>
                  {STATUS_LABEL[s]}
                </option>
              ))}
            </Select>
          )}
        </Field>
        {status === "lost" ? (
          <LostReasonField />
        ) : (
          <fieldset className="space-y-3 rounded-md border border-border p-3">
            <label className="flex items-center gap-2 text-sm font-medium">
              <input type="checkbox" className="size-4 accent-lime-strong" checked={next} onChange={(e) => setNext(e.target.checked)} />
              Schedule the next follow-up
            </label>
            {next && (
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label="When">{(id) => <Input id={id} name="next_at" type="datetime-local" required defaultValue={localInputAt(2)} />}</Field>
                <Field label="How">{(id) => <ChannelSelect id={id} defaultValue={followup.channel} />}</Field>
              </div>
            )}
          </fieldset>
        )}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={complete.isPending}>
            Save outcome
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

export function LostReasonField({ defaultValue }: { defaultValue?: string | null }) {
  return (
    <Field label="Why was it lost?">
      {(id) => (
        <>
          <Input id={id} name="lost_reason" required maxLength={200} list={`${id}-reasons`} defaultValue={defaultValue ?? ""} />
          <datalist id={`${id}-reasons`}>
            {LOST_REASONS.map((r) => (
              <option key={r} value={r} />
            ))}
          </datalist>
        </>
      )}
    </Field>
  );
}

/** Status change; "lost" asks for a reason, "visit booked" for the visit time. */
export function StatusDialog({ lead, status, onClose }: { lead: LeadDetail; status: EditableStatus; onClose: () => void }) {
  const update = useUpdateLead(lead.id);
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    update.mutate(
      {
        status,
        lost_reason: status === "lost" ? str(f, "lost_reason") : undefined,
        visit_at: status === "visit_scheduled" ? fromLocalInput(f.get("visit_at")) : undefined,
      },
      { onSuccess: onClose },
    );
  };
  return (
    <Dialog open onClose={onClose} title={`Mark as ${STATUS_LABEL[status].toLowerCase()}`}>
      <form onSubmit={submit} className="space-y-4">
        {update.error && <Alert tone="danger">{leadError(update.error)}</Alert>}
        {status === "lost" && (
          <>
            <LostReasonField defaultValue={lead.lost_reason} />
            <p className="text-sm text-text-muted">Open follow-ups are cancelled. You can reopen the enquiry later.</p>
          </>
        )}
        {status === "visit_scheduled" && (
          <Field label="Visit time">{(id) => <Input id={id} name="visit_at" type="datetime-local" required defaultValue={toLocalInput(lead.visit_at) || localInputAt(1, 18)} />}</Field>
        )}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" variant={status === "lost" ? "destructive" : "primary"} disabled={update.isPending}>
            Confirm
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
