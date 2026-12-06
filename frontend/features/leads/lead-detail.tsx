"use client";

import { ArrowLeft, CalendarPlus, Mail, MessageCircle, Pencil, Phone, UserCheck } from "lucide-react";
import Link from "next/link";
import { useState, type FormEvent } from "react";

import { DefinitionList } from "@/components/data/data";
import { ErrorState } from "@/components/states/error-state";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Select, Textarea } from "@/components/ui/controls";
import { Skeleton } from "@/components/ui/skeleton";
import { useLeadConversation } from "@/features/whatsapp/api";
import { ChatThread, Composer } from "@/features/whatsapp/chat";
import { ApiError } from "@/lib/api/errors";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatDateTime, formatRelative } from "@/lib/format";
import { cn } from "@/lib/utils";

import {
  CHANNEL_LABEL,
  EDITABLE,
  SOURCE_LABEL,
  STATUS_LABEL,
  STATUS_TONE,
  leadError,
  useAddLeadNote,
  useCancelFollowup,
  useLead,
  useUpdateLead,
  type Activity,
  type EditableStatus,
  type Followup,
  type LeadDetail,
} from "./api";
import { ConvertDialog } from "./convert-dialog";
import { CompleteFollowupDialog, FollowupDialog, LeadFormDialog, StatusDialog } from "./lead-dialogs";

export function LeadDetailView({ id }: { id: string }) {
  const { me } = useAuth();
  const can = (p: string) => me?.permissions.includes(p) ?? false;
  const { data: lead, error, isPending, refetch } = useLead(id);
  const update = useUpdateLead(id);
  const [editing, setEditing] = useState(false);
  const [statusTo, setStatusTo] = useState<EditableStatus | null>(null);
  const [converting, setConverting] = useState(false);
  const [scheduling, setScheduling] = useState(false);

  if (isPending) return <Skeleton className="h-96" />;
  if (error) return <ErrorState error={error} title="Couldn't load the enquiry" onRetry={() => void refetch()} />;
  const open = lead.status !== "converted" && lead.status !== "lost";
  const manage = can("leads.manage") && lead.status !== "converted";

  const changeStatus = (s: EditableStatus) => {
    if (s === "lost" || s === "visit_scheduled") setStatusTo(s);
    else update.mutate({ status: s });
  };

  return (
    <div className="space-y-5">
      <Link href="/gym/leads" className="inline-flex items-center gap-1 text-sm text-text-muted hover:text-text">
        <ArrowLeft aria-hidden className="size-4" /> Enquiries
      </Link>
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <h1 className="flex flex-wrap items-center gap-2 font-display text-3xl font-extrabold tracking-tight">
            {lead.name}
            <Badge tone={STATUS_TONE[lead.status]}>{STATUS_LABEL[lead.status]}</Badge>
          </h1>
          <p className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-text-muted">
            {lead.phone && (
              <a href={`tel:${lead.phone}`} className="inline-flex items-center gap-1 hover:text-text">
                <Phone aria-hidden className="size-4" /> {lead.phone}
              </a>
            )}
            {lead.email && (
              <a href={`mailto:${lead.email}`} className="inline-flex items-center gap-1 hover:text-text">
                <Mail aria-hidden className="size-4" /> {lead.email}
              </a>
            )}
            <span>Added {formatRelative(lead.created_at)}</span>
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {manage && (
            <Select aria-label="Change status" value="" onChange={(e) => e.target.value && changeStatus(e.target.value as EditableStatus)} className="w-48" disabled={update.isPending}>
              <option value="">{open ? "Move to…" : "Reopen as…"}</option>
              {EDITABLE.filter((s) => s !== lead.status).map((s) => (
                <option key={s} value={s}>
                  {STATUS_LABEL[s]}
                </option>
              ))}
            </Select>
          )}
          {lead.status !== "converted" && can("leads.convert") && (
            <Button onClick={() => setConverting(true)}>
              <UserCheck aria-hidden /> Convert to member
            </Button>
          )}
        </div>
      </header>

      {update.error && <Alert tone="danger">{leadError(update.error)}</Alert>}
      {lead.status === "converted" && lead.converted_member_id && (
        <Alert tone="success">
          Joined {formatDateTime(lead.converted_at)} as{" "}
          <Link href={`/gym/members/${lead.converted_member_id}`} className="font-semibold underline">
            {lead.member_name ?? "member"} {lead.member_code && `(${lead.member_code})`}
          </Link>
          .
        </Alert>
      )}
      {lead.status === "lost" && <Alert tone="info">Lost: {lead.lost_reason}. Reopen it from “Reopen as…” if they come back.</Alert>}

      <div className="grid gap-5 lg:grid-cols-3">
        <div className="space-y-5 lg:col-span-2">
          {can("whatsapp.send") && <WhatsAppPanel lead={lead} />}
          <Timeline lead={lead} canNote={can("leads.manage")} />
        </div>
        <div className="space-y-5">
          <Card>
            <CardHeader className="flex flex-row items-start justify-between gap-2">
              <CardTitle>Details</CardTitle>
              {manage && (
                <Button size="icon" variant="ghost" aria-label="Edit details" onClick={() => setEditing(true)}>
                  <Pencil />
                </Button>
              )}
            </CardHeader>
            <CardContent>
              <DefinitionList
                items={[
                  ["Source", SOURCE_LABEL[lead.source]],
                  ["Interested in", lead.interest ?? "–"],
                  ["Duration", lead.preferred_duration ?? "–"],
                  ["Plan", lead.interested_plan_name ?? "–"],
                  ["Branch", lead.branch_name ?? "Any"],
                  ["Owner", lead.assigned_name ?? "Unassigned"],
                  ["Visit", lead.visit_at ? formatDateTime(lead.visit_at) : "–"],
                  ["Last contact", lead.last_contacted_at ? formatRelative(lead.last_contacted_at) : "Not yet"],
                ]}
              />
              <ConsentRow lead={lead} canEdit={manage} />
            </CardContent>
          </Card>
          <FollowupsCard lead={lead} canManage={manage && open} onSchedule={() => setScheduling(true)} />
        </div>
      </div>

      {editing && <LeadFormDialog lead={lead} onClose={() => setEditing(false)} />}
      {statusTo && <StatusDialog lead={lead} status={statusTo} onClose={() => setStatusTo(null)} />}
      {converting && <ConvertDialog lead={lead} onClose={() => setConverting(false)} />}
      {scheduling && <FollowupDialog leadId={lead.id} onClose={() => setScheduling(false)} />}
    </div>
  );
}

function ConsentRow({ lead, canEdit }: { lead: LeadDetail; canEdit: boolean }) {
  const update = useUpdateLead(lead.id);
  const consented = lead.whatsapp_opt_in_at !== null && lead.whatsapp_opt_out_at === null;
  return (
    <div className="mt-4 space-y-1 border-t border-border pt-3 text-sm">
      <p className="font-medium">WhatsApp consent</p>
      <p className="text-text-muted">
        {consented
          ? `Agreed ${formatDateTime(lead.whatsapp_opt_in_at)}`
          : lead.whatsapp_opt_out_at
            ? `Withdrawn ${formatDateTime(lead.whatsapp_opt_out_at)}`
            : "Not recorded. Replies are still possible for 24 h after they message you."}
      </p>
      {canEdit && (
        <Button size="sm" variant="secondary" disabled={update.isPending} onClick={() => update.mutate({ whatsapp_opt_in: !consented })}>
          {consented ? "Record withdrawal" : "Record consent"}
        </Button>
      )}
    </div>
  );
}

function FollowupsCard({ lead, canManage, onSchedule }: { lead: LeadDetail; canManage: boolean; onSchedule: () => void }) {
  const cancel = useCancelFollowup();
  const [completing, setCompleting] = useState<Followup | null>(null);
  const openOnes = lead.followups.filter((f) => !f.done_at && !f.cancelled_at).sort((a, b) => a.due_at.localeCompare(b.due_at));
  const past = lead.followups.filter((f) => f.done_at);
  return (
    <Card>
      <CardHeader className="flex flex-row items-start justify-between gap-2">
        <div>
          <CardTitle>Follow-ups</CardTitle>
          <CardDescription>{openOnes.length ? `${openOnes.length} open` : "None booked"}</CardDescription>
        </div>
        {canManage && (
          <Button size="sm" variant="secondary" onClick={onSchedule}>
            <CalendarPlus aria-hidden /> Schedule
          </Button>
        )}
      </CardHeader>
      <CardContent className="space-y-3">
        {cancel.error && <Alert tone="danger">{leadError(cancel.error)}</Alert>}
        {openOnes.map((f) => (
          <div key={f.id} className={cn("space-y-2 rounded-md border p-3 text-sm", f.overdue ? "border-danger" : "border-border")}>
            <p className={cn("font-medium", f.overdue && "text-danger")}>
              {CHANNEL_LABEL[f.channel]} · {formatDateTime(f.due_at)}
              {f.overdue && " (overdue)"}
            </p>
            {f.note && <p>{f.note}</p>}
            {f.assigned_name && <p className="text-xs text-text-muted">{f.assigned_name}</p>}
            {canManage && (
              <div className="flex gap-2">
                <Button size="sm" onClick={() => setCompleting(f)}>
                  Done
                </Button>
                <Button size="sm" variant="ghost" disabled={cancel.isPending} onClick={() => cancel.mutate({ leadId: lead.id, id: f.id })}>
                  Cancel
                </Button>
              </div>
            )}
          </div>
        ))}
        {past.length > 0 && (
          <details className="text-sm">
            <summary className="cursor-pointer text-text-muted">{past.length} completed</summary>
            <ul className="mt-2 space-y-2">
              {past.map((f) => (
                <li key={f.id}>
                  <span className="text-text-muted">
                    {CHANNEL_LABEL[f.channel]} · {formatDateTime(f.done_at)}:
                  </span>{" "}
                  {f.outcome}
                </li>
              ))}
            </ul>
          </details>
        )}
      </CardContent>
      {completing && <CompleteFollowupDialog followup={completing} onClose={() => setCompleting(null)} />}
    </Card>
  );
}

const ACTIVITY_LABEL: Record<string, string> = {
  created: "Enquiry added",
  note: "Note",
  status: "Status changed",
  assigned: "Owner changed",
  followup_scheduled: "Follow-up booked",
  followup_done: "Follow-up done",
  followup_cancelled: "Follow-up cancelled",
  opt_in: "WhatsApp consent recorded",
  opt_out: "WhatsApp consent withdrawn",
  converted: "Joined as a member",
};

function activityText(a: Activity): string | null {
  if (a.kind === "status" && a.data) {
    const from = STATUS_LABEL[a.data.from as keyof typeof STATUS_LABEL] ?? String(a.data.from);
    const to = STATUS_LABEL[a.data.to as keyof typeof STATUS_LABEL] ?? String(a.data.to);
    return `${from} → ${to}${a.data.via === "whatsapp" ? " (WhatsApp reply sent)" : ""}${a.body ? `: ${a.body}` : ""}`;
  }
  if (a.kind === "followup_scheduled" && a.data?.due_at) {
    return `${CHANNEL_LABEL[a.data.channel as keyof typeof CHANNEL_LABEL] ?? ""} on ${formatDateTime(String(a.data.due_at))}${a.body ? `: ${a.body}` : ""}`;
  }
  if (a.kind === "created" && a.data?.source && !a.body) return `Source: ${SOURCE_LABEL[a.data.source as keyof typeof SOURCE_LABEL] ?? a.data.source}`;
  return a.body;
}

function Timeline({ lead, canNote }: { lead: LeadDetail; canNote: boolean }) {
  const add = useAddLeadNote(lead.id);
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    const body = String(new FormData(form).get("note") ?? "").trim();
    if (body) add.mutate(body, { onSuccess: () => form.reset() });
  };
  return (
    <Card>
      <CardHeader>
        <CardTitle>Timeline</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        {canNote && (
          <form onSubmit={submit} className="space-y-2">
            {add.error && <Alert tone="danger">{leadError(add.error)}</Alert>}
            <Textarea name="note" aria-label="Add a note" rows={2} maxLength={1000} placeholder="Add a note (call summary, preferences, objections…)" />
            <div className="flex justify-end">
              <Button size="sm" type="submit" disabled={add.isPending}>
                Add note
              </Button>
            </div>
          </form>
        )}
        <ol className="space-y-3 border-l border-border pl-4">
          {lead.activities.map((a) => {
            const text = activityText(a);
            return (
              <li key={a.id} className="text-sm">
                <p className="font-medium">{ACTIVITY_LABEL[a.kind] ?? a.kind}</p>
                {text && <p className="whitespace-pre-line">{text}</p>}
                <p className="text-xs text-text-muted">
                  {formatDateTime(a.created_at)}
                  {a.actor_name ? ` · ${a.actor_name}` : a.kind === "created" || a.kind.startsWith("opt") ? " · WhatsApp" : ""}
                </p>
              </li>
            );
          })}
        </ol>
      </CardContent>
    </Card>
  );
}

function WhatsAppPanel({ lead }: { lead: LeadDetail }) {
  const { data, error, isPending } = useLeadConversation(lead.id);
  if (error instanceof ApiError && error.isFeatureLocked) return null;
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <MessageCircle aria-hidden className="size-5" /> WhatsApp
          {data?.conversation?.window_open && <Badge tone="success">Replies open until {formatDateTime(data.conversation.window_closes_at)}</Badge>}
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        {isPending ? (
          <Skeleton className="h-32" />
        ) : error ? (
          <Alert tone="danger">{leadError(error)}</Alert>
        ) : (
          <>
            {data.conversation && <ChatThread messages={data.conversation.messages} />}
            {!data.rules.account_connected ? (
              <p className="text-sm text-text-muted">
                {data.rules.blocked_reason}{" "}
                <Link href="/gym/leads/whatsapp" className="font-medium text-accent-text hover:underline">
                  WhatsApp setup
                </Link>
              </p>
            ) : (
              <Composer target={{ leadId: lead.id }} rules={data.rules} defaults={[lead.name.split(" ")[0] ?? lead.name, lead.interest ?? ""]} />
            )}
          </>
        )}
      </CardContent>
    </Card>
  );
}
