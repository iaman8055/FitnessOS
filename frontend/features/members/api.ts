"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import type { components } from "@/lib/api/generated/schema";

type S = components["schemas"];
export type MemberListItem = S["MemberListItem"];
export type MemberDetail = S["MemberDetailOut"];
export type Term = S["TermOut"];
export type Payment = S["PaymentOut"];
export type MembershipPlan = S["MembershipPlanOut"];
export type MemberStatus = MemberListItem["status"];
export type PaymentMethod = Payment["method"];

export const memberKeys = {
  list: (p: object) => ["gym", "members", "list", p] as const,
  detail: (id: string) => ["gym", "members", "detail", id] as const,
  plans: (archived: boolean) => ["gym", "membership-plans", archived] as const,
  payments: (p: object) => ["gym", "payments", p] as const,
  reports: (p: object) => ["gym", "reports", p] as const,
  reminders: ["gym", "reminder-rules"] as const,
};

export type MemberFilters = {
  q?: string;
  status?: MemberStatus;
  expiring?: boolean;
  withBalance?: boolean;
  branchId?: string;
  page: number;
};

export function useMembers(f: MemberFilters) {
  return useQuery({
    queryKey: memberKeys.list(f),
    placeholderData: keepPreviousData,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/gym/members", {
          params: {
            query: {
              q: f.q || undefined,
              status: f.status,
              expiring_within_days: f.expiring ? 7 : undefined,
              with_balance: f.withBalance || undefined,
              branch_id: f.branchId,
              page: f.page,
              page_size: 25,
            },
          },
        }),
      ),
  });
}

export function useMember(id: string) {
  return useQuery({
    queryKey: memberKeys.detail(id),
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/members/{member_id}", { params: { path: { member_id: id } } })),
  });
}

export function useMembershipPlans(includeArchived = false) {
  return useQuery({
    queryKey: memberKeys.plans(includeArchived),
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/gym/membership-plans", { params: { query: { include_archived: includeArchived } } })),
  });
}

/** After any member-affecting write: refresh lists, dashboards and reports; seed the detail. */
function useMemberWrite<T>(fn: (input: T) => Promise<MemberDetail>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (detail) => {
      qc.setQueryData(memberKeys.detail(detail.id), detail);
      for (const k of ["members", "payments", "reports", "dashboard"]) void qc.invalidateQueries({ queryKey: ["gym", k] });
    },
  });
}

export function useCreateMember() {
  return useMemberWrite(async (body: S["MemberCreate"]) => unwrap(await api.POST("/api/v1/gym/members", { body })));
}

export function useUpdateMember(id: string) {
  return useMemberWrite(async (body: S["MemberUpdate"]) =>
    unwrap(await api.PATCH("/api/v1/gym/members/{member_id}", { params: { path: { member_id: id } }, body })),
  );
}

export function useSellMembership(memberId: string) {
  return useMemberWrite(async (body: S["SellBody"]) =>
    unwrap(await api.POST("/api/v1/gym/members/{member_id}/subscriptions", { params: { path: { member_id: memberId } }, body })),
  );
}

export function useRenewMembership(memberId: string) {
  return useMemberWrite(async ({ body, key }: { body: S["RenewBody"]; key: string }) =>
    unwrap(
      await api.POST("/api/v1/gym/members/{member_id}/renew", {
        params: { path: { member_id: memberId }, header: { "Idempotency-Key": key } },
        body,
      }),
    ),
  );
}

export function useFreeze() {
  return useMemberWrite(async ({ id, body }: { id: string; body: S["FreezeBody"] }) =>
    unwrap(await api.POST("/api/v1/gym/member-subscriptions/{subscription_id}/freeze", { params: { path: { subscription_id: id } }, body })),
  );
}

export function useUnfreeze() {
  return useMemberWrite(async (id: string) =>
    unwrap(await api.POST("/api/v1/gym/member-subscriptions/{subscription_id}/unfreeze", { params: { path: { subscription_id: id } } })),
  );
}

export function useCancelTerm() {
  return useMemberWrite(async ({ id, body }: { id: string; body: S["CancelBody"] }) =>
    unwrap(await api.POST("/api/v1/gym/member-subscriptions/{subscription_id}/cancel", { params: { path: { subscription_id: id } }, body })),
  );
}

export function useRecordPayment() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ body, key }: { body: S["MemberPaymentCreate"]; key: string }) =>
      unwrap(await api.POST("/api/v1/gym/payments", { params: { header: { "Idempotency-Key": key } }, body })),
    onSuccess: () => {
      for (const k of ["members", "payments", "reports", "dashboard"]) void qc.invalidateQueries({ queryKey: ["gym", k] });
    },
  });
}

export function useVoidPayment() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, reason }: { id: string; reason: string }) =>
      unwrap(await api.POST("/api/v1/gym/payments/{payment_id}/void", { params: { path: { payment_id: id } }, body: { reason } })),
    onSuccess: () => {
      for (const k of ["members", "payments", "reports", "dashboard"]) void qc.invalidateQueries({ queryKey: ["gym", k] });
    },
  });
}

export function useAddNote(memberId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: { body: string; visibility: "staff" | "trainer" }) =>
      unwrap(await api.POST("/api/v1/gym/members/{member_id}/notes", { params: { path: { member_id: memberId } }, body })),
    onSuccess: () => void qc.invalidateQueries({ queryKey: memberKeys.detail(memberId) }),
  });
}

export function useInviteMember(memberId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (email: string | null) =>
      unwrap(await api.POST("/api/v1/gym/members/{member_id}/invite", { params: { path: { member_id: memberId } }, body: { email } })),
    onSuccess: () => void qc.invalidateQueries({ queryKey: memberKeys.detail(memberId) }),
  });
}

export function useDeleteMember() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) => {
      const r = await api.DELETE("/api/v1/gym/members/{member_id}", { params: { path: { member_id: id } } });
      if (!r.response.ok) throw ApiError.from(r.response.status, r.error, r.response.headers.get("x-request-id"));
    },
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["gym", "members"] }),
  });
}

/** Receipts need the bearer token, so fetch as a blob and open it in a new tab. */
export async function openReceipt(kind: "gym" | "me", paymentId: string): Promise<void> {
  const tab = window.open("", "_blank");
  const result =
    kind === "gym"
      ? await api.GET("/api/v1/gym/payments/{payment_id}/receipt", { params: { path: { payment_id: paymentId } }, parseAs: "blob" })
      : await api.GET("/api/v1/me/payments/{payment_id}/receipt", { params: { path: { payment_id: paymentId } }, parseAs: "blob" });
  if (!result.response.ok || !result.data) {
    tab?.close();
    throw ApiError.from(result.response.status, null, result.response.headers.get("x-request-id"));
  }
  const url = URL.createObjectURL(result.data as Blob);
  if (tab) tab.location.href = url;
  else window.location.href = url;
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

export const METHOD_LABEL: Record<PaymentMethod, string> = {
  cash: "Cash",
  upi: "UPI",
  card: "Card",
  bank_transfer: "Bank transfer",
  cheque: "Cheque",
  other: "Other",
};

export const STATUS_LABEL: Record<string, string> = {
  none: "No membership",
  scheduled: "Starts soon",
  active: "Active",
  frozen: "Frozen",
  grace: "Grace period",
  expired: "Expired",
  cancelled: "Cancelled",
};

export function memberTone(status: string): "success" | "info" | "warning" | "danger" | "neutral" {
  return status === "active"
    ? "success"
    : status === "frozen" || status === "scheduled"
      ? "info"
      : status === "grace"
        ? "warning"
        : status === "expired" || status === "cancelled"
          ? "danger"
          : "neutral";
}
