"use client";

import { ArrowLeft, CreditCard, FileText, Pencil, PlusCircle, RefreshCw, Smartphone, Snowflake, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { DefinitionList, StatCard, Table, Td, Th } from "@/components/data/data";
import { FormField } from "@/components/forms/form-field";
import { ErrorState } from "@/components/states/error-state";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, Select, Textarea } from "@/components/ui/controls";
import { Dialog } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { useBranches } from "@/features/gym-settings/api";
import { AiDraftsCard } from "@/features/ai/ai-drafts-card";
import { MemberAttendanceCard } from "@/features/attendance/member-attendance-card";
import { MemberNutritionCard } from "@/features/nutrition/member-nutrition-card";
import { ProgressPanel } from "@/features/nutrition/progress-panel";
import { MemberTrainersCard } from "@/features/trainers/member-trainers-card";
import { MemberWorkoutsCard } from "@/features/workouts/member-workouts-card";
import { ApiError } from "@/lib/api/errors";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatDate, formatDateTime } from "@/lib/format";
import { formatMoney, parseMoney } from "@/lib/money";

import {
  memberTone,
  METHOD_LABEL,
  openReceipt,
  STATUS_LABEL,
  useAddNote,
  useCancelTerm,
  useDeleteMember,
  useFreeze,
  useInviteMember,
  useMember,
  useMembershipPlans,
  useRecordPayment,
  useRenewMembership,
  useSellMembership,
  useUnfreeze,
  useUpdateMember,
  useVoidPayment,
  type MemberDetail,
  type Payment,
  type PaymentMethod,
  type Term,
} from "./api";

const errorText = (e: unknown) => (e instanceof ApiError ? e.detail : "Something went wrong. Try again.");
type DialogKind = null | "edit" | "sell" | "renew" | "pay" | "invite" | "delete";

export function MemberDetailView({ memberId }: { memberId: string }) {
  const { me } = useAuth();
  const can = (k: string) => me?.permissions.includes(k) ?? false;
  const { data: m, error, isPending, refetch } = useMember(memberId);
  const [dialog, setDialog] = useState<DialogKind>(null);
  const [freezing, setFreezing] = useState<Term | null>(null);
  const [cancelling, setCancelling] = useState<Term | null>(null);
  const [voiding, setVoiding] = useState<Payment | null>(null);
  const unfreeze = useUnfreeze();
  const [receiptError, setReceiptError] = useState("");

  if (isPending) {
    return (
      <div className="space-y-4" aria-busy="true">
        <Skeleton className="h-9 w-72" />
        <div className="grid gap-4 sm:grid-cols-3">
          {Array.from({ length: 3 }, (_, i) => (
            <Skeleton key={i} className="h-24" />
          ))}
        </div>
        <Skeleton className="h-64" />
      </div>
    );
  }
  if (error) return <ErrorState error={error} title="Couldn't load this member" onRetry={() => void refetch()} />;

  const current = m.terms.find((t) => ["active", "frozen", "grace"].includes(t.status));
  const upcoming = m.terms.filter((t) => t.status === "scheduled");
  const hasLive = Boolean(current || upcoming.length);
  const close = () => setDialog(null);

  return (
    <div className="space-y-6">
      <Link href="/gym/members" className="inline-flex items-center gap-1 text-sm font-medium text-accent-text hover:underline">
        <ArrowLeft aria-hidden className="size-4" /> Members
      </Link>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-bold leading-8">{m.full_name}</h1>
            <Badge tone={memberTone(m.status)}>{STATUS_LABEL[m.status]}</Badge>
            {m.app_status === "active" && (
              <Badge tone="neutral">
                <Smartphone aria-hidden className="size-3" /> App
              </Badge>
            )}
            {m.app_status === "invited" && <Badge tone="info">App invite sent</Badge>}
          </div>
          <p className="text-sm text-text-muted">
            {m.member_code} · member since {formatDate(m.joined_on)}
            {m.branch_name && ` · ${m.branch_name}`}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {can("memberships.sell") && (
            <Button onClick={() => setDialog(hasLive || m.terms.length ? "renew" : "sell")}>
              {m.terms.length ? <RefreshCw aria-hidden /> : <PlusCircle aria-hidden />} {m.terms.length ? "Renew" : "Sell membership"}
            </Button>
          )}
          {can("payments.record") && m.balance_minor > 0 && (
            <Button variant="accent" onClick={() => setDialog("pay")}>
              <CreditCard aria-hidden /> Take payment
            </Button>
          )}
          {can("members.update") && (
            <Button variant="secondary" onClick={() => setDialog("edit")}>
              <Pencil aria-hidden /> Edit
            </Button>
          )}
          {can("members.invite") && m.app_status !== "active" && (
            <Button variant="secondary" onClick={() => setDialog("invite")}>
              <Smartphone aria-hidden /> {m.app_status === "invited" ? "Resend app invite" : "Invite to app"}
            </Button>
          )}
          {can("members.delete") && !hasLive && (
            <Button variant="ghost" aria-label="Delete member" onClick={() => setDialog("delete")}>
              <Trash2 aria-hidden />
            </Button>
          )}
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-3">
        <StatCard
          label="Current membership"
          value={current?.plan_name ?? (upcoming[0] ? "Starts soon" : "None")}
          hint={
            current
              ? `${STATUS_LABEL[current.status]} · ends ${formatDate(current.end_date)}${current.days_left ? ` (${current.days_left} days left)` : ""}`
              : upcoming[0]
                ? `${upcoming[0].plan_name} from ${formatDate(upcoming[0].start_date)}`
                : undefined
          }
        />
        <StatCard
          label="Balance due"
          value={<span className={m.balance_minor > 0 ? "text-danger" : ""}>{formatMoney(m.balance_minor, "INR")}</span>}
        />
        <StatCard label="Paid to date" value={formatMoney(m.payments.filter((p) => p.status === "recorded").reduce((s, p) => s + p.amount_minor, 0), "INR")} />
      </div>

      {(unfreeze.error || receiptError) && <Alert tone="danger">{receiptError || errorText(unfreeze.error)}</Alert>}

      <Card>
        <CardHeader>
          <CardTitle>Memberships</CardTitle>
        </CardHeader>
        <CardContent>
          {m.terms.length === 0 ? (
            <p className="text-sm text-text-muted">No memberships yet.</p>
          ) : (
            <ul className="divide-y divide-border">
              {m.terms.map((t) => {
                const openFreeze = t.freezes.find((f) => !f.ended_early_on && f.end_date >= new Date().toISOString().slice(0, 10));
                const canManage = can("memberships.manage");
                return (
                  <li key={t.id} className="space-y-2 py-4 first:pt-0 last:pb-0">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-semibold">{t.plan_name}</span>
                        <Badge tone={memberTone(t.status)}>{STATUS_LABEL[t.status]}</Badge>
                        {t.renewed_from_id && <Badge tone="neutral">Renewal</Badge>}
                      </div>
                      {canManage && (
                        <div className="flex flex-wrap gap-1">
                          {["active", "scheduled"].includes(t.status) && t.freezes_used < t.freeze_max_times && (
                            <Button size="sm" variant="ghost" onClick={() => setFreezing(t)}>
                              <Snowflake aria-hidden /> Freeze
                            </Button>
                          )}
                          {openFreeze && (
                            <Button size="sm" variant="ghost" disabled={unfreeze.isPending} onClick={() => unfreeze.mutate(t.id)}>
                              End freeze
                            </Button>
                          )}
                          {!["cancelled", "expired"].includes(t.status) && (
                            <Button size="sm" variant="ghost" onClick={() => setCancelling(t)}>
                              Cancel
                            </Button>
                          )}
                        </div>
                      )}
                    </div>
                    <p className="text-sm text-text-muted">
                      {formatDate(t.start_date)} – {formatDate(t.end_date)}
                      {t.grace_days > 0 && ` · ${t.grace_days}-day grace`}
                      {t.freeze_max_times > 0 && ` · freezes ${t.freeze_days_used}/${t.freeze_max_days} days used`}
                    </p>
                    <p className="text-sm">
                      Due {formatMoney(t.amount_due_minor, t.currency)}
                      {t.discount_minor > 0 && <span className="text-text-muted"> (after {formatMoney(t.discount_minor, t.currency)} discount)</span>} · paid{" "}
                      {formatMoney(t.paid_minor, t.currency)}
                      {t.balance_minor > 0 && <strong className="text-danger"> · {formatMoney(t.balance_minor, t.currency)} owed</strong>}
                    </p>
                    {t.freezes.length > 0 && (
                      <ul className="text-xs text-text-muted">
                        {t.freezes.map((f) => (
                          <li key={f.id}>
                            Frozen {formatDate(f.start_date)} – {formatDate(f.end_date)}
                            {f.ended_early_on && ` (ended early ${formatDate(f.ended_early_on)})`}
                            {f.reason && ` · ${f.reason}`}
                          </li>
                        ))}
                      </ul>
                    )}
                    {t.status === "cancelled" && t.cancel_reason && <p className="text-xs text-text-muted">Cancelled: {t.cancel_reason}</p>}
                  </li>
                );
              })}
            </ul>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Payments</CardTitle>
        </CardHeader>
        <CardContent>
          {m.payments.length === 0 ? (
            <p className="text-sm text-text-muted">No payments yet.</p>
          ) : (
            <Table>
              <thead>
                <tr>
                  <Th>Receipt</Th>
                  <Th>Date</Th>
                  <Th>Method</Th>
                  <Th className="text-right">Amount</Th>
                  <Th className="sr-only">Actions</Th>
                </tr>
              </thead>
              <tbody>
                {m.payments.map((p) => (
                  <tr key={p.id} className={p.status === "void" ? "text-text-muted line-through" : ""}>
                    <Td className="font-mono text-xs">{p.receipt_no}</Td>
                    <Td className="whitespace-nowrap">{formatDateTime(p.paid_at)}</Td>
                    <Td>
                      {METHOD_LABEL[p.method]}
                      {p.reference && <span className="text-xs text-text-muted"> · {p.reference}</span>}
                    </Td>
                    <Td className="tabular text-right">{formatMoney(p.amount_minor, p.currency)}</Td>
                    <Td className="whitespace-nowrap text-right">
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => openReceipt("gym", p.id).catch((e: unknown) => setReceiptError(errorText(e)))}
                      >
                        <FileText aria-hidden /> Receipt
                      </Button>
                      {p.status === "recorded" && can("payments.void") && (
                        <Button size="sm" variant="ghost" onClick={() => setVoiding(p)}>
                          Void
                        </Button>
                      )}
                    </Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          )}
        </CardContent>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Details</CardTitle>
          </CardHeader>
          <CardContent>
            <DefinitionList
              items={[
                ["Phone", m.phone],
                ["Email", m.email],
                ["Date of birth", m.date_of_birth ? formatDate(m.date_of_birth) : null],
                ["Sex", m.sex],
                ["Home branch", m.branch_name],
                [
                  "Emergency contact",
                  m.emergency_contact
                    ? `${m.emergency_contact.name ?? ""}${m.emergency_contact.relation ? ` (${m.emergency_contact.relation})` : ""} · ${m.emergency_contact.phone ?? ""}`
                    : null,
                ],
              ]}
            />
          </CardContent>
        </Card>
        <NotesCard member={m} canWrite={can("members.update")} />
        {(can("trainers.read") || can("trainers.manage")) && <MemberTrainersCard member={m} canManage={can("trainers.manage")} />}
        {can("attendance.read") && <MemberAttendanceCard member={{ id: m.id, name: `${m.first_name} ${m.last_name ?? ""}`.trim(), code: m.member_code }} />}
        {can("workouts.read") && <MemberWorkoutsCard memberId={m.id} memberName={m.first_name} basePath="/gym/workouts" />}
        {can("nutrition.read") && <MemberNutritionCard memberId={m.id} memberName={m.first_name} basePath="/gym/nutrition" />}
        {can("ai.generate") && <AiDraftsCard memberId={m.id} workoutsPath="/gym/workouts" nutritionPath="/gym/nutrition" />}
      </div>
      {can("progress.read") && (
        <section className="space-y-3">
          <h2 className="text-lg font-semibold">Progress</h2>
          <ProgressPanel memberId={m.id} canRecord={can("progress.record")} canSetTargets={can("nutrition.manage")} canCalculate={can("nutrition.read")} />
        </section>
      )}

      <EditDialog open={dialog === "edit"} onClose={close} member={m} />
      <SellDialog open={dialog === "sell" || dialog === "renew"} renew={dialog === "renew"} onClose={close} member={m} />
      <PaymentDialog open={dialog === "pay"} onClose={close} member={m} />
      <InviteDialog open={dialog === "invite"} onClose={close} member={m} />
      <DeleteDialog open={dialog === "delete"} onClose={close} member={m} />
      <FreezeDialog term={freezing} onClose={() => setFreezing(null)} />
      <CancelDialog term={cancelling} onClose={() => setCancelling(null)} />
      <VoidDialog payment={voiding} onClose={() => setVoiding(null)} />
    </div>
  );
}

function NotesCard({ member, canWrite }: { member: MemberDetail; canWrite: boolean }) {
  const add = useAddNote(member.id);
  const [body, setBody] = useState("");
  const [shared, setShared] = useState(false);
  return (
    <Card>
      <CardHeader>
        <CardTitle>Staff notes</CardTitle>
        <CardDescription>Never visible to the member. Shared notes are also visible to assigned trainers.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        {canWrite && (
          <form
            className="space-y-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (body.trim()) add.mutate({ body: body.trim(), visibility: shared ? "trainer" : "staff" }, { onSuccess: () => setBody("") });
            }}
          >
            <Textarea aria-label="New note" value={body} onChange={(e) => setBody(e.target.value)} maxLength={2000} className="min-h-16" />
            {add.error && <Alert tone="danger">{errorText(add.error)}</Alert>}
            <div className="flex items-center justify-between gap-2">
              <label className="flex items-center gap-2 text-xs text-text-muted">
                <input type="checkbox" checked={shared} onChange={(e) => setShared(e.target.checked)} className="size-3.5 accent-lime-strong" />
                Share with the member&apos;s trainers
              </label>
              <Button size="sm" type="submit" disabled={add.isPending || !body.trim()}>
                Add note
              </Button>
            </div>
          </form>
        )}
        {member.notes.length === 0 ? (
          <p className="text-sm text-text-muted">No notes.</p>
        ) : (
          <ul className="space-y-3">
            {member.notes.map((n) => (
              <li key={n.id} className="text-sm">
                <p className="whitespace-pre-wrap">{n.body}</p>
                <p className="text-xs text-text-muted">
                  {n.author_name ?? "Staff"} · {formatDateTime(n.created_at)}
                  {n.visibility === "trainer" && " · shared with trainers"}
                </p>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

function Actions({ onCancel, pending, label, destructive }: { onCancel: () => void; pending: boolean; label: string; destructive?: boolean }) {
  return (
    <div className="flex justify-end gap-2">
      <Button type="button" variant="secondary" onClick={onCancel}>
        Cancel
      </Button>
      <Button type="submit" variant={destructive ? "destructive" : "primary"} disabled={pending}>
        {pending ? "Saving…" : label}
      </Button>
    </div>
  );
}

function EditDialog({ open, onClose, member }: { open: boolean; onClose: () => void; member: MemberDetail }) {
  const update = useUpdateMember(member.id);
  const branches = useBranches();
  const [dup, setDup] = useState(false);
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const t = (k: string) => String(f.get(k) ?? "").trim() || null;
    const ecName = t("ec_name");
    update.mutate(
      {
        first_name: t("first_name") ?? member.first_name,
        last_name: t("last_name"),
        phone: t("phone"),
        email: t("email"),
        date_of_birth: t("date_of_birth"),
        sex: (t("sex") as "female" | "male" | "other" | null) ?? null,
        home_branch_id: t("home_branch_id"),
        member_code: t("member_code") ?? member.member_code,
        emergency_contact: ecName ? { name: ecName, phone: t("ec_phone") ?? "", relation: t("ec_relation") } : null,
        allow_duplicate_phone: dup,
      },
      {
        onSuccess: () => {
          setDup(false);
          onClose();
        },
        onError: (err) => setDup(err instanceof ApiError && err.code === "DUPLICATE_PHONE"),
      },
    );
  };
  const ec = member.emergency_contact;
  return (
    <Dialog open={open} onClose={onClose} title="Edit member" className="max-w-2xl">
      <form key={member.id} onSubmit={submit} className="space-y-4">
        {update.error && (
          <Alert tone="danger">
            {errorText(update.error)} {dup && "Save again to keep the duplicate number."}
          </Alert>
        )}
        <div className="grid gap-4 sm:grid-cols-2">
          <FormField label="First name" name="first_name" required defaultValue={member.first_name} />
          <FormField label="Last name" name="last_name" defaultValue={member.last_name ?? ""} />
          <FormField label="Phone" name="phone" type="tel" defaultValue={member.phone ?? ""} />
          <FormField label="Email" name="email" type="email" defaultValue={member.email ?? ""} />
          <FormField label="Date of birth" name="date_of_birth" type="date" defaultValue={member.date_of_birth ?? ""} />
          <Field label="Sex">
            {(id) => (
              <Select id={id} name="sex" defaultValue={member.sex ?? ""}>
                <option value="">Prefer not to say</option>
                <option value="female">Female</option>
                <option value="male">Male</option>
                <option value="other">Other</option>
              </Select>
            )}
          </Field>
          <FormField label="Member code" name="member_code" defaultValue={member.member_code} pattern="[A-Za-z0-9-]+" />
          <Field label="Home branch">
            {(id) => (
              <Select id={id} name="home_branch_id" defaultValue={member.home_branch_id ?? ""}>
                <option value="">Not set</option>
                {branches.data?.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.name}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <FormField label="Emergency contact name" name="ec_name" defaultValue={ec?.name ?? ""} />
          <FormField label="Emergency contact phone" name="ec_phone" type="tel" defaultValue={ec?.phone ?? ""} />
        </div>
        <FormField label="Relation" name="ec_relation" defaultValue={ec?.relation ?? ""} />
        <Actions onCancel={onClose} pending={update.isPending} label="Save" />
      </form>
    </Dialog>
  );
}

function SellDialog({ open, onClose, member, renew }: { open: boolean; onClose: () => void; member: MemberDetail; renew: boolean }) {
  const plans = useMembershipPlans();
  const sell = useSellMembership(member.id);
  const renewal = useRenewMembership(member.id);
  const [key] = useState(() => crypto.randomUUID());
  const lastPlan = member.terms[0]?.plan_id;
  const [planId, setPlanId] = useState("");
  const chosen = plans.data?.find((p) => p.id === (planId || lastPlan)) ?? plans.data?.[0];
  const mutation = renew ? renewal : sell;
  return (
    <Dialog
      open={open}
      onClose={() => {
        mutation.reset();
        onClose();
      }}
      title={renew ? "Renew membership" : "Sell membership"}
      description={renew ? "Starts the day after the current membership ends (or today if it has ended)." : undefined}
    >
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (!chosen) return;
          const f = new FormData(e.currentTarget);
          const discount = parseMoney(String(f.get("discount") || "0")) ?? 0;
          const reason = String(f.get("discount_reason") ?? "").trim() || null;
          if (renew) {
            renewal.mutate({ key, body: { plan_id: chosen.id, discount_minor: discount, discount_reason: reason } }, { onSuccess: onClose });
          } else {
            sell.mutate(
              { plan_id: chosen.id, start_date: String(f.get("start_date") || "") || null, discount_minor: discount, discount_reason: reason },
              { onSuccess: onClose },
            );
          }
        }}
      >
        {mutation.error && <Alert tone="danger">{errorText(mutation.error)}</Alert>}
        <Field label="Plan">
          {(id) => (
            <Select id={id} value={chosen?.id ?? ""} onChange={(e) => setPlanId(e.target.value)}>
              {plans.data?.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} · {formatMoney(p.price_minor, p.currency)}
                </option>
              ))}
            </Select>
          )}
        </Field>
        {!renew && <FormField label="Start date" name="start_date" type="date" hint="Defaults to today" />}
        <div className="grid gap-4 sm:grid-cols-2">
          <FormField label="Discount (₹)" name="discount" inputMode="decimal" />
          <FormField label="Discount reason" name="discount_reason" maxLength={200} />
        </div>
        {chosen && !member.terms.length && chosen.registration_fee_minor > 0 && (
          <p className="text-sm text-text-muted">Includes a one-time registration fee of {formatMoney(chosen.registration_fee_minor, chosen.currency)}.</p>
        )}
        <Actions onCancel={onClose} pending={mutation.isPending} label={renew ? "Renew" : "Sell membership"} />
      </form>
    </Dialog>
  );
}

function PaymentDialog({ open, onClose, member }: { open: boolean; onClose: () => void; member: MemberDetail }) {
  const record = useRecordPayment();
  const [key, setKey] = useState(() => crypto.randomUUID());
  const close = () => {
    record.reset();
    setKey(crypto.randomUUID());
    onClose();
  };
  return (
    <Dialog open={open} onClose={close} title="Take payment" description={`Balance due ${formatMoney(member.balance_minor, "INR")}. Applied to the oldest dues first.`}>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          const amount = parseMoney(String(f.get("amount")));
          if (!amount) return;
          record.mutate(
            {
              key,
              body: {
                member_id: member.id,
                amount_minor: amount,
                method: f.get("method") as PaymentMethod,
                reference: String(f.get("reference") ?? "").trim() || null,
                notes: String(f.get("notes") ?? "").trim() || null,
              },
            },
            { onSuccess: close },
          );
        }}
      >
        {record.error && <Alert tone="danger">{errorText(record.error)}</Alert>}
        <div className="grid gap-4 sm:grid-cols-2">
          <FormField label="Amount (₹)" name="amount" inputMode="decimal" required defaultValue={(member.balance_minor / 100).toFixed(2)} />
          <Field label="Method">
            {(id) => (
              <Select id={id} name="method" defaultValue="upi">
                {Object.entries(METHOD_LABEL).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        </div>
        <FormField label="Reference" name="reference" placeholder="UPI ref, cheque no., last 4 digits" />
        <FormField label="Notes" name="notes" />
        <Actions onCancel={close} pending={record.isPending} label="Record payment" />
      </form>
    </Dialog>
  );
}

function InviteDialog({ open, onClose, member }: { open: boolean; onClose: () => void; member: MemberDetail }) {
  const invite = useInviteMember(member.id);
  return (
    <Dialog open={open} onClose={() => { invite.reset(); onClose(); }} title="Invite to the member app" description="They get an email link to set a password and see their membership and payments.">
      {invite.isSuccess ? (
        <div className="space-y-4">
          <Alert tone="success">Invitation sent to {invite.data.email}.</Alert>
          <div className="flex justify-end">
            <Button onClick={() => { invite.reset(); onClose(); }}>Done</Button>
          </div>
        </div>
      ) : (
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            invite.mutate(String(new FormData(e.currentTarget).get("email") ?? "").trim() || null);
          }}
        >
          {invite.error && <Alert tone="danger">{errorText(invite.error)}</Alert>}
          <FormField label="Email" name="email" type="email" required defaultValue={member.email ?? ""} />
          <Actions onCancel={onClose} pending={invite.isPending} label="Send invitation" />
        </form>
      )}
    </Dialog>
  );
}

function DeleteDialog({ open, onClose, member }: { open: boolean; onClose: () => void; member: MemberDetail }) {
  const remove = useDeleteMember();
  const router = useRouter();
  return (
    <Dialog open={open} onClose={onClose} title={`Delete ${member.full_name}?`} description="The member is archived: payments and membership history stay in your records and reports. App access is turned off.">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          remove.mutate(member.id, { onSuccess: () => router.replace("/gym/members") });
        }}
      >
        {remove.error && <Alert tone="danger">{errorText(remove.error)}</Alert>}
        <Actions onCancel={onClose} pending={remove.isPending} label="Delete member" destructive />
      </form>
    </Dialog>
  );
}

function FreezeDialog({ term, onClose }: { term: Term | null; onClose: () => void }) {
  const freeze = useFreeze();
  const left = term ? term.freeze_max_days - term.freeze_days_used : 0;
  return (
    <Dialog
      open={term !== null}
      onClose={() => { freeze.reset(); onClose(); }}
      title="Freeze membership"
      description={term ? `${left} freeze day(s) and ${term.freeze_max_times - term.freezes_used} freeze(s) left. The end date moves out by the frozen days.` : undefined}
    >
      {term && (
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            freeze.mutate(
              { id: term.id, body: { start_date: String(f.get("start")), end_date: String(f.get("end")), reason: String(f.get("reason") ?? "").trim() || null } },
              { onSuccess: () => { freeze.reset(); onClose(); } },
            );
          }}
        >
          {freeze.error && <Alert tone="danger">{errorText(freeze.error)}</Alert>}
          <div className="grid gap-4 sm:grid-cols-2">
            <FormField label="From" name="start" type="date" required defaultValue={new Date().toISOString().slice(0, 10)} />
            <FormField label="To" name="end" type="date" required />
          </div>
          <FormField label="Reason" name="reason" placeholder="Travel, injury…" maxLength={200} />
          <Actions onCancel={onClose} pending={freeze.isPending} label="Freeze" />
        </form>
      )}
    </Dialog>
  );
}

function CancelDialog({ term, onClose }: { term: Term | null; onClose: () => void }) {
  const cancel = useCancelTerm();
  return (
    <Dialog open={term !== null} onClose={() => { cancel.reset(); onClose(); }} title={`Cancel ${term?.plan_name ?? ""}?`} description="Payments already recorded are kept. Refunds aren't handled here.">
      {term && (
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            cancel.mutate(
              { id: term.id, body: { reason: String(f.get("reason")).trim(), waive_balance: f.get("waive") === "on" } },
              { onSuccess: () => { cancel.reset(); onClose(); } },
            );
          }}
        >
          {cancel.error && <Alert tone="danger">{errorText(cancel.error)}</Alert>}
          <Field label="Reason">{(id) => <Textarea id={id} name="reason" required minLength={3} maxLength={500} />}</Field>
          {term.balance_minor > 0 && (
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" name="waive" className="size-4 accent-lime-strong" />
              Write off the unpaid {formatMoney(term.balance_minor, term.currency)}
            </label>
          )}
          <Actions onCancel={onClose} pending={cancel.isPending} label="Cancel membership" destructive />
        </form>
      )}
    </Dialog>
  );
}

function VoidDialog({ payment, onClose }: { payment: Payment | null; onClose: () => void }) {
  const voidPayment = useVoidPayment();
  return (
    <Dialog open={payment !== null} onClose={() => { voidPayment.reset(); onClose(); }} title={`Void ${payment?.receipt_no ?? ""}?`} description="The amount goes back onto the member's balance. The receipt stays on record, marked void.">
      {payment && (
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            voidPayment.mutate(
              { id: payment.id, reason: String(new FormData(e.currentTarget).get("reason")).trim() },
              { onSuccess: () => { voidPayment.reset(); onClose(); } },
            );
          }}
        >
          {voidPayment.error && <Alert tone="danger">{errorText(voidPayment.error)}</Alert>}
          <Field label="Reason">{(id) => <Textarea id={id} name="reason" required minLength={3} maxLength={500} />}</Field>
          <Actions onCancel={onClose} pending={voidPayment.isPending} label="Void payment" destructive />
        </form>
      )}
    </Dialog>
  );
}
