"use client";

import { CheckCircle2 } from "lucide-react";
import Link from "next/link";
import { useMemo, useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Field, Select } from "@/components/ui/controls";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { MemberSearch, type PickedMember } from "@/features/attendance/member-search";
import { isoToday } from "@/features/attendance/api";
import { useBranches } from "@/features/gym-settings/api";
import { METHOD_LABEL, useMembershipPlans, type PaymentMethod } from "@/features/members/api";
import { useTrainers } from "@/features/trainers/api";
import { ApiError } from "@/lib/api/errors";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatMoney, parseMoney } from "@/lib/money";

import { leadError, useConvertLead, type ConvertBody, type LeadDetail } from "./api";

function splitName(name: string): [string, string] {
  const parts = name.trim().split(/\s+/);
  return [parts[0] ?? name, parts.slice(1).join(" ")];
}

/**
 * Enquiry → member in one step: the member, their first membership, the payment taken at the
 * desk and a trainer are saved together (all or nothing).
 */
export function ConvertDialog({ lead, onClose }: { lead: LeadDetail; onClose: () => void }) {
  const { me } = useAuth();
  const can = (p: string) => me?.permissions.includes(p) ?? false;
  const convert = useConvertLead(lead.id);
  const plans = useMembershipPlans();
  const branches = useBranches();
  const trainers = useTrainers(false, can("trainers.manage"));
  const [first, last] = splitName(lead.name);

  const [mode, setMode] = useState<"new" | "existing">(can("members.create") ? "new" : "existing");
  const [existing, setExisting] = useState<PickedMember | null>(null);
  const [allowDup, setAllowDup] = useState(false);
  const [sell, setSell] = useState(can("memberships.sell"));
  const [planId, setPlanId] = useState(lead.interested_plan_id ?? "");
  const [discount, setDiscount] = useState("");
  const [pay, setPay] = useState(can("payments.record"));
  const [amount, setAmount] = useState<string | null>(null);
  const [assign, setAssign] = useState(false);

  const plan = plans.data?.find((p) => p.id === planId);
  const discountMinor = parseMoney(discount || "0") ?? 0;
  // Registration fee applies to a member's first term, so only for a brand-new member.
  const dueMinor = useMemo(
    () => (plan ? Math.max(0, plan.price_minor + (mode === "new" ? plan.registration_fee_minor : 0) - discountMinor) : 0),
    [plan, mode, discountMinor],
  );
  const amountText = amount ?? (dueMinor ? String(dueMinor / 100) : "");
  const dupPhone = convert.error instanceof ApiError && convert.error.code === "DUPLICATE_PHONE";

  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const s = (k: string) => String(f.get(k) ?? "").trim() || null;
    const body: ConvertBody = {
      member:
        mode === "new"
          ? {
              first_name: s("first_name")!,
              last_name: s("last_name"),
              phone: s("phone"),
              email: s("email"),
              date_of_birth: s("date_of_birth"),
              sex: s("sex") as "female" | "male" | "other" | null,
              home_branch_id: s("home_branch_id"),
            }
          : null,
      existing_member_id: mode === "existing" ? (existing?.id ?? null) : null,
      allow_duplicate_phone: allowDup,
      membership: sell && planId ? { plan_id: planId, start_date: s("start_date"), discount_minor: discountMinor, discount_reason: s("discount_reason") } : null,
      payment:
        sell && pay && planId && (parseMoney(amountText) ?? 0) > 0
          ? { amount_minor: parseMoney(amountText)!, method: f.get("method") as PaymentMethod, reference: s("reference") }
          : null,
      trainer: assign && s("trainer_id") ? { trainer_gym_user_id: s("trainer_id")!, role: "primary" } : null,
    };
    convert.mutate(body);
  };

  if (convert.data) {
    const r = convert.data;
    return (
      <Dialog open onClose={onClose} title="Welcome aboard">
        <div className="space-y-4">
          <p className="flex items-start gap-2">
            <CheckCircle2 aria-hidden className="mt-0.5 size-5 text-success" />
            <span>
              {lead.name} is now member <strong>{r.member_code}</strong>
              {r.subscription_id && ", with a membership"}
              {r.receipt_no && `, receipt ${r.receipt_no}`}
              {r.assignment_id && ", trainer assigned"}.
            </span>
          </p>
          <p className="text-sm text-text-muted">Invite them to the member app from their profile when they’re ready.</p>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={onClose}>
              Close
            </Button>
            <Button asChild>
              <Link href={`/gym/members/${r.member_id}`}>Open member</Link>
            </Button>
          </div>
        </div>
      </Dialog>
    );
  }

  return (
    <Dialog open onClose={onClose} title={`Convert ${lead.name} to a member`} description="Everything below is saved together. If any part fails, nothing is saved." className="max-w-2xl">
      <form onSubmit={submit} className="space-y-5">
        {convert.error && <Alert tone="danger">{leadError(convert.error)}</Alert>}
        {dupPhone && (
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" className="size-4 accent-lime-strong" checked={allowDup} onChange={(e) => setAllowDup(e.target.checked)} />
            Create a new member anyway (or link the existing member below)
          </label>
        )}

        <fieldset className="space-y-3">
          <legend className="text-sm font-semibold">Member</legend>
          <div role="radiogroup" className="flex gap-4 text-sm">
            <label className="flex items-center gap-2">
              <input type="radio" name="mode" checked={mode === "new"} onChange={() => setMode("new")} className="accent-lime-strong" disabled={!can("members.create")} /> New member
            </label>
            <label className="flex items-center gap-2">
              <input type="radio" name="mode" checked={mode === "existing"} onChange={() => setMode("existing")} className="accent-lime-strong" /> Already a member (returning)
            </label>
          </div>
          {mode === "existing" ? (
            <MemberSearch value={existing} onChange={setExisting} />
          ) : (
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="First name">{(id) => <Input id={id} name="first_name" required maxLength={80} defaultValue={first} />}</Field>
              <Field label="Last name">{(id) => <Input id={id} name="last_name" maxLength={80} defaultValue={last} />}</Field>
              <Field label="Phone">{(id) => <Input id={id} name="phone" type="tel" maxLength={20} defaultValue={lead.phone ?? ""} />}</Field>
              <Field label="Email">{(id) => <Input id={id} name="email" type="email" defaultValue={lead.email ?? ""} />}</Field>
              <Field label="Date of birth">{(id) => <Input id={id} name="date_of_birth" type="date" max={isoToday()} />}</Field>
              <Field label="Sex">
                {(id) => (
                  <Select id={id} name="sex" defaultValue="">
                    <option value="">Prefer not to say</option>
                    <option value="female">Female</option>
                    <option value="male">Male</option>
                    <option value="other">Other</option>
                  </Select>
                )}
              </Field>
              {(branches.data?.length ?? 0) > 1 && (
                <Field label="Home branch">
                  {(id) => (
                    <Select id={id} name="home_branch_id" defaultValue={lead.branch_id ?? ""}>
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
            </div>
          )}
        </fieldset>

        {can("memberships.sell") && (
          <fieldset className="space-y-3 rounded-md border border-border p-3">
            <label className="flex items-center gap-2 text-sm font-semibold">
              <input type="checkbox" className="size-4 accent-lime-strong" checked={sell} onChange={(e) => setSell(e.target.checked)} />
              Sell a membership
            </label>
            {sell && (
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label="Plan">
                  {(id) => (
                    <Select id={id} required value={planId} onChange={(e) => (setPlanId(e.target.value), setAmount(null))}>
                      <option value="">Choose a plan</option>
                      {plans.data?.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.name} · {formatMoney(p.price_minor, p.currency)}
                        </option>
                      ))}
                    </Select>
                  )}
                </Field>
                <Field label="Starts">{(id) => <Input id={id} name="start_date" type="date" defaultValue={isoToday()} />}</Field>
                <Field label="Discount (optional)">
                  {(id) => <Input id={id} inputMode="decimal" value={discount} onChange={(e) => (setDiscount(e.target.value), setAmount(null))} placeholder="0" />}
                </Field>
                <Field label="Discount reason">{(id) => <Input id={id} name="discount_reason" maxLength={200} placeholder="Joining offer" />}</Field>
                {plan && (
                  <p className="text-sm sm:col-span-2">
                    Due: <strong>{formatMoney(dueMinor, plan.currency)}</strong>
                    {mode === "new" && plan.registration_fee_minor > 0 && <span className="text-text-muted"> (includes {formatMoney(plan.registration_fee_minor, plan.currency)} registration)</span>}
                  </p>
                )}
              </div>
            )}
          </fieldset>
        )}

        {sell && can("payments.record") && (
          <fieldset className="space-y-3 rounded-md border border-border p-3">
            <label className="flex items-center gap-2 text-sm font-semibold">
              <input type="checkbox" className="size-4 accent-lime-strong" checked={pay} onChange={(e) => setPay(e.target.checked)} />
              Record a payment now
            </label>
            {pay && (
              <div className="grid gap-4 sm:grid-cols-3">
                <Field label="Amount">{(id) => <Input id={id} inputMode="decimal" required value={amountText} onChange={(e) => setAmount(e.target.value)} />}</Field>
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
                <Field label="Reference">{(id) => <Input id={id} name="reference" maxLength={100} placeholder="UPI ref" />}</Field>
              </div>
            )}
          </fieldset>
        )}

        {can("trainers.manage") && (trainers.data?.length ?? 0) > 0 && (
          <fieldset className="space-y-3 rounded-md border border-border p-3">
            <label className="flex items-center gap-2 text-sm font-semibold">
              <input type="checkbox" className="size-4 accent-lime-strong" checked={assign} onChange={(e) => setAssign(e.target.checked)} />
              Assign a trainer
            </label>
            {assign && (
              <Field label="Primary trainer">
                {(id) => (
                  <Select id={id} name="trainer_id" required defaultValue="">
                    <option value="">Choose a trainer</option>
                    {trainers.data
                      ?.filter((t) => t.status === "active")
                      .map((t) => (
                        <option key={t.gym_user_id} value={t.gym_user_id}>
                          {t.full_name}
                          {t.accepting_clients ? "" : " (not taking clients)"}
                        </option>
                      ))}
                  </Select>
                )}
              </Field>
            )}
          </fieldset>
        )}

        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={convert.isPending || (mode === "existing" && !existing)}>
            {convert.isPending ? "Saving…" : "Convert"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
