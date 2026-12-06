"use client";

import { useQuery } from "@tanstack/react-query";
import { FileText, LogOut } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { MyAchievements, PrivacyCard } from "@/features/community/member-profile-community";
import { METHOD_LABEL, openReceipt } from "@/features/members/api";
import { NotificationPreferencesCard } from "@/features/notifications/preferences";
import { api, unwrap } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatDate } from "@/lib/format";
import { formatMoney } from "@/lib/money";

import { useMyMembership } from "./member-home";

export function MemberProfile() {
  const { me, logout } = useAuth();
  const router = useRouter();
  const membership = useMyMembership();
  const payments = useQuery({ queryKey: ["me", "payments"], queryFn: async () => unwrap(await api.GET("/api/v1/me/payments")) });
  const [error, setError] = useState("");

  return (
    <div className="space-y-6 pt-2">
      <div>
        <h1 className="font-display text-2xl font-extrabold">{me?.user.full_name}</h1>
        <p className="text-sm text-text-muted">{me?.user.email ?? me?.user.phone}</p>
        {membership.data && (
          <p className="text-sm text-text-muted">
            {membership.data.member_code}
            {membership.data.branch_name && ` · ${membership.data.branch_name}`}
          </p>
        )}
      </div>

      <section aria-labelledby="history" className="space-y-2">
        <h2 id="history" className="font-semibold">
          Membership history
        </h2>
        {membership.isPending ? (
          <Skeleton className="h-20" />
        ) : (
          <ul className="space-y-2">
            {[...(membership.data?.upcoming ?? []), ...(membership.data?.current ? [membership.data.current] : []), ...(membership.data?.history ?? [])].map((t) => (
              <li key={t.id} className="rounded-lg bg-graphite p-3 text-sm">
                <div className="flex justify-between gap-2">
                  <span className="font-medium">{t.plan_name}</span>
                  <span className="text-text-muted capitalize">{t.status}</span>
                </div>
                <p className="text-text-muted">
                  {formatDate(t.start_date)} – {formatDate(t.end_date)}
                </p>
              </li>
            ))}
            {membership.data && !membership.data.current && membership.data.history.length === 0 && membership.data.upcoming.length === 0 && (
              <li className="text-sm text-text-muted">No memberships yet.</li>
            )}
          </ul>
        )}
      </section>

      <section aria-labelledby="payments" className="space-y-2">
        <h2 id="payments" className="font-semibold">
          Payments
        </h2>
        {error && <Alert tone="danger">{error}</Alert>}
        {payments.isPending ? (
          <Skeleton className="h-20" />
        ) : !payments.data?.length ? (
          <p className="text-sm text-text-muted">No payments yet.</p>
        ) : (
          <ul className="space-y-2">
            {payments.data.map((p) => (
              <li key={p.id} className="flex items-center justify-between gap-3 rounded-lg bg-graphite p-3 text-sm">
                <div>
                  <p className="font-medium tabular">{formatMoney(p.amount_minor, p.currency)}</p>
                  <p className="text-xs text-text-muted">
                    {formatDate(p.paid_at)} · {METHOD_LABEL[p.method]} · {p.receipt_no}
                  </p>
                </div>
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => openReceipt("me", p.id).catch((e: unknown) => setError(e instanceof ApiError ? e.detail : "Couldn't open the receipt."))}
                >
                  <FileText aria-hidden /> Receipt
                </Button>
              </li>
            ))}
          </ul>
        )}
      </section>

      <MyAchievements />

      <NotificationPreferencesCard tone="dark" />

      <PrivacyCard />

      <Button
        variant="secondary"
        size="lg"
        className="w-full"
        onClick={() => void logout().then(() => router.replace("/login"))}
      >
        <LogOut aria-hidden /> Sign out
      </Button>
    </div>
  );
}
