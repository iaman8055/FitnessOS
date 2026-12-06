"use client";

import { useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, UserPlus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useRef, useState } from "react";

import { PageHeader } from "@/components/data/data";
import { FormField } from "@/components/forms/form-field";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, Select } from "@/components/ui/controls";
import { useBranches } from "@/features/gym-settings/api";
import { api, unwrap } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatMoney, parseMoney } from "@/lib/money";

import { METHOD_LABEL, useMembershipPlans, type PaymentMethod } from "./api";

/**
 * Register → (optionally) sell a membership → (optionally) take a payment. Each step is its own
 * API call; if a later step fails, the member already exists and the error says what's left.
 */
export function MemberOnboarding() {
  const router = useRouter();
  const qc = useQueryClient();
  const { me } = useAuth();
  const can = (k: string) => me?.permissions.includes(k) ?? false;
  const branches = useBranches();
  const plans = useMembershipPlans();
  const [planId, setPlanId] = useState("");
  const [discount, setDiscount] = useState("");
  const [paying, setPaying] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ message: string; memberId?: string; duplicate?: boolean } | null>(null);
  const idemKey = useMemo(() => crypto.randomUUID(), []);

  const plan = plans.data?.find((p) => p.id === planId);
  const gross = plan ? plan.price_minor + plan.registration_fee_minor : 0;
  const discountMinor = parseMoney(discount || "0") ?? 0;
  const due = Math.max(0, gross - discountMinor);

  const formRef = useRef<HTMLFormElement>(null);
  const submit = async (form: HTMLFormElement, allowDuplicate = false) => {
    const f = new FormData(form);
    const t = (k: string) => String(f.get(k) ?? "").trim() || null;
    setBusy(true);
    setError(null);
    let memberId: string | undefined;
    try {
      const ecName = t("ec_name");
      const member = unwrap(
        await api.POST("/api/v1/gym/members", {
          body: {
            first_name: t("first_name") ?? "",
            last_name: t("last_name"),
            phone: t("phone"),
            email: t("email"),
            date_of_birth: t("date_of_birth"),
            sex: (t("sex") as "female" | "male" | "other" | null) ?? null,
            home_branch_id: t("home_branch_id"),
            emergency_contact: ecName ? { name: ecName, phone: t("ec_phone") ?? "", relation: t("ec_relation") } : null,
            allow_duplicate_phone: allowDuplicate,
          },
        }),
      );
      memberId = member.id;
      if (plan && can("memberships.sell")) {
        unwrap(
          await api.POST("/api/v1/gym/members/{member_id}/subscriptions", {
            params: { path: { member_id: member.id } },
            body: { plan_id: plan.id, start_date: t("start_date"), discount_minor: discountMinor, discount_reason: t("discount_reason") },
          }),
        );
        const amount = parseMoney(paying || "0") ?? 0;
        if (amount > 0 && can("payments.record")) {
          unwrap(
            await api.POST("/api/v1/gym/payments", {
              params: { header: { "Idempotency-Key": idemKey } },
              body: { member_id: member.id, amount_minor: amount, method: f.get("method") as PaymentMethod, reference: t("reference") },
            }),
          );
        }
      }
      for (const k of ["members", "payments", "dashboard", "reports"]) void qc.invalidateQueries({ queryKey: ["gym", k] });
      router.push(`/gym/members/${member.id}`);
    } catch (err) {
      const apiErr = err instanceof ApiError ? err : null;
      setError({
        message: memberId
          ? `The member was created, but the next step failed: ${apiErr?.detail ?? "unknown error"}. Finish it from their page.`
          : (apiErr?.detail ?? "Couldn't add the member."),
        memberId,
        duplicate: apiErr?.code === "DUPLICATE_PHONE",
      });
      setBusy(false);
    }
  };

  return (
    <form
      ref={formRef}
      onSubmit={(e) => {
        e.preventDefault();
        void submit(e.currentTarget);
      }}
      className="mx-auto max-w-3xl space-y-5"
    >
      <Link href="/gym/members" className="inline-flex items-center gap-1 text-sm font-medium text-accent-text hover:underline">
        <ArrowLeft aria-hidden className="size-4" /> Members
      </Link>
      <PageHeader title="Add member" description="Register the member, then optionally sell a membership and take a payment." />
      {error && (
        <Alert tone="danger">
          {error.message}{" "}
          {error.memberId && (
            <Link href={`/gym/members/${error.memberId}`} className="font-medium underline">
              Open member
            </Link>
          )}
          {error.duplicate && (
            <Button
              type="button"
              size="sm"
              variant="secondary"
              className="ml-2"
              onClick={() => formRef.current && void submit(formRef.current, true)}
            >
              Save anyway
            </Button>
          )}
        </Alert>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Details</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-4 sm:grid-cols-2">
          <FormField label="First name" name="first_name" required maxLength={80} />
          <FormField label="Last name" name="last_name" maxLength={80} />
          <FormField label="Phone" name="phone" type="tel" placeholder="98765 43210" />
          <FormField label="Email" name="email" type="email" hint="Needed to invite them to the member app" />
          <FormField label="Date of birth" name="date_of_birth" type="date" />
          <Field label="Sex (for fitness calculations)">
            {(id) => (
              <Select id={id} name="sex" defaultValue="">
                <option value="">Prefer not to say</option>
                <option value="female">Female</option>
                <option value="male">Male</option>
                <option value="other">Other</option>
              </Select>
            )}
          </Field>
          {(branches.data?.length ?? 0) > 0 && (
            <Field label="Home branch">
              {(id) => (
                <Select id={id} name="home_branch_id" defaultValue={branches.data!.length === 1 ? branches.data![0]!.id : ""}>
                  {branches.data!.length > 1 && <option value="">Not set</option>}
                  {branches.data!.filter((b) => b.status === "active").map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.name}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Emergency contact</CardTitle>
          <CardDescription>Optional.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-4 sm:grid-cols-3">
          <FormField label="Name" name="ec_name" />
          <FormField label="Phone" name="ec_phone" type="tel" />
          <FormField label="Relation" name="ec_relation" />
        </CardContent>
      </Card>

      {can("memberships.sell") && (
        <Card>
          <CardHeader>
            <CardTitle>Membership</CardTitle>
            <CardDescription>Optional. You can also sell one later from the member&apos;s page.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {plans.data?.length === 0 ? (
              <Alert tone="info">
                No membership plans yet.{" "}
                <Link href="/gym/membership-plans" className="font-medium underline">
                  Create one
                </Link>
                .
              </Alert>
            ) : (
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label="Plan">
                  {(id) => (
                    <Select id={id} value={planId} onChange={(e) => { setPlanId(e.target.value); setPaying(""); }}>
                      <option value="">No membership now</option>
                      {plans.data?.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.name} · {formatMoney(p.price_minor, p.currency)}
                        </option>
                      ))}
                    </Select>
                  )}
                </Field>
                {plan && (
                  <>
                    <FormField label="Start date" name="start_date" type="date" hint="Defaults to today" />
                    <FormField label="Discount (₹)" inputMode="decimal" value={discount} onChange={(e) => setDiscount(e.target.value)} />
                    <FormField label="Discount reason" name="discount_reason" maxLength={200} />
                    <p className="text-sm sm:col-span-2">
                      Total due: <strong className="tabular">{formatMoney(due, plan.currency)}</strong>
                      {plan.registration_fee_minor > 0 && (
                        <span className="text-text-muted"> (includes {formatMoney(plan.registration_fee_minor, plan.currency)} registration)</span>
                      )}
                    </p>
                  </>
                )}
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {plan && can("payments.record") && (
        <Card>
          <CardHeader>
            <CardTitle>Payment</CardTitle>
            <CardDescription>Optional. Part payments are fine; the rest stays as a balance.</CardDescription>
          </CardHeader>
          <CardContent className="grid gap-4 sm:grid-cols-3">
            <FormField
              label="Amount received (₹)"
              inputMode="decimal"
              value={paying}
              placeholder={(due / 100).toFixed(2)}
              onChange={(e) => setPaying(e.target.value)}
              error={paying && (parseMoney(paying) === null || (parseMoney(paying) ?? 0) > due) ? "Enter an amount up to the total due" : undefined}
            />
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
            <FormField label="Reference" name="reference" placeholder="UPI ref / last 4 digits" />
          </CardContent>
        </Card>
      )}

      <div className="flex justify-end gap-2">
        <Button type="button" variant="secondary" asChild>
          <Link href="/gym/members">Cancel</Link>
        </Button>
        <Button type="submit" disabled={busy}>
          <UserPlus aria-hidden /> {busy ? "Saving…" : "Add member"}
        </Button>
      </div>
    </form>
  );
}
