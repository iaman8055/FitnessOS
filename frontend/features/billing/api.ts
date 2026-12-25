"use client";

import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import { api, unwrap, unwrapEmpty } from "@/lib/api/client";
import type { components } from "@/lib/api/generated/schema";

type S = components["schemas"];
export type Plan = S["PlanOut"];
export type PlanFeature = S["PlanFeatureOut"];
export type Feature = S["FeatureOut"];
export type Invoice = S["InvoiceOut"];
export type SubscriptionOverview = S["SubscriptionOverviewOut"];
export type Entitlement = S["EntitlementOut"];

export const billingKeys = {
  features: ["platform", "features"] as const,
  plans: ["platform", "plans"] as const,
  plan: (id: string) => ["platform", "plans", id] as const,
  invoices: (p: object) => ["platform", "invoices", p] as const,
  gymSubscription: (id: string) =>
    ["platform", "gym-subscription", id] as const,
  mySubscription: ["gym", "subscription"] as const,
};

export function useFeatures() {
  return useQuery({
    queryKey: billingKeys.features,
    queryFn: async () => unwrap(await api.GET("/api/v1/platform/features")),
    staleTime: Infinity,
  });
}

export function usePlans() {
  return useQuery({
    queryKey: billingKeys.plans,
    queryFn: async () => unwrap(await api.GET("/api/v1/platform/plans")),
  });
}

export function usePlan(id: string) {
  return useQuery({
    queryKey: billingKeys.plan(id),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/platform/plans/{plan_id}", {
          params: { path: { plan_id: id } },
        }),
      ),
  });
}

function usePlanMutation<T>(fn: (input: T) => Promise<Plan>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (plan) => {
      qc.setQueryData(billingKeys.plan(plan.id), plan);
      void qc.invalidateQueries({ queryKey: billingKeys.plans });
    },
  });
}

export function useCreatePlan() {
  return usePlanMutation(async (body: S["PlanCreate"]) =>
    unwrap(await api.POST("/api/v1/platform/plans", { body })),
  );
}

export function useUpdatePlan(id: string) {
  return usePlanMutation(async (body: S["PlanUpdate"]) =>
    unwrap(
      await api.PATCH("/api/v1/platform/plans/{plan_id}", {
        params: { path: { plan_id: id } },
        body,
      }),
    ),
  );
}

export function useSetPlanFeatures(id: string) {
  return usePlanMutation(async (features: PlanFeature[]) =>
    unwrap(
      await api.PUT("/api/v1/platform/plans/{plan_id}/features", {
        params: { path: { plan_id: id } },
        body: { features },
      }),
    ),
  );
}

export function useAddPrice(id: string) {
  return usePlanMutation(async (body: S["PriceCreate"]) =>
    unwrap(
      await api.POST("/api/v1/platform/plans/{plan_id}/prices", {
        params: { path: { plan_id: id } },
        body,
      }),
    ),
  );
}

export function useDeactivatePrice(id: string) {
  return usePlanMutation(async (priceId: string) =>
    unwrap(
      await api.POST(
        "/api/v1/platform/plans/{plan_id}/prices/{price_id}/deactivate",
        {
          params: { path: { plan_id: id, price_id: priceId } },
        },
      ),
    ),
  );
}

export function useInvoices(params: {
  status?: "issued" | "paid" | "void" | "overdue";
  page: number;
  gymId?: string;
}) {
  return useQuery({
    queryKey: billingKeys.invoices(params),
    placeholderData: keepPreviousData,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/platform/invoices", {
          params: {
            query: {
              status: params.status,
              page: params.page,
              page_size: 25,
              gym_id: params.gymId,
            },
          },
        }),
      ),
  });
}

function useInvalidateBilling() {
  const qc = useQueryClient();
  return () => void qc.invalidateQueries({ queryKey: ["platform"] });
}

export function useRecordPayment() {
  const done = useInvalidateBilling();
  return useMutation({
    mutationFn: async (input: {
      invoiceId: string;
      idempotencyKey: string;
      body: S["PaymentCreate"];
    }) =>
      unwrap(
        await api.POST("/api/v1/platform/invoices/{invoice_id}/payments", {
          params: {
            path: { invoice_id: input.invoiceId },
            header: { "Idempotency-Key": input.idempotencyKey },
          },
          body: input.body,
        }),
      ),
    onSuccess: done,
  });
}

export function useVoidInvoice() {
  const done = useInvalidateBilling();
  return useMutation({
    mutationFn: async ({
      invoiceId,
      reason,
    }: {
      invoiceId: string;
      reason: string;
    }) =>
      unwrap(
        await api.POST("/api/v1/platform/invoices/{invoice_id}/void", {
          params: { path: { invoice_id: invoiceId } },
          body: { reason },
        }),
      ),
    onSuccess: done,
  });
}

export function useRunLifecycle() {
  const done = useInvalidateBilling();
  return useMutation({
    mutationFn: async () =>
      unwrap(await api.POST("/api/v1/platform/billing/run-lifecycle")),
    onSuccess: done,
  });
}

// --- gym subscriptions (platform) ----------------------------------------------------------

export function useGymSubscription(gymId: string) {
  return useQuery({
    queryKey: billingKeys.gymSubscription(gymId),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/platform/gyms/{gym_id}/subscription", {
          params: { path: { gym_id: gymId } },
        }),
      ),
  });
}

function useSubscriptionMutation<T>(
  gymId: string,
  fn: (input: T) => Promise<SubscriptionOverview | void>,
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (data) => {
      if (data) qc.setQueryData(billingKeys.gymSubscription(gymId), data);
      void qc.invalidateQueries({ queryKey: ["platform"] });
    },
  });
}

export function useAssignPlan(gymId: string) {
  return useSubscriptionMutation(gymId, async (body: S["AssignPlan"]) =>
    unwrap(
      await api.POST("/api/v1/platform/gyms/{gym_id}/subscription", {
        params: { path: { gym_id: gymId } },
        body,
      }),
    ),
  );
}

export function useCancelSubscription(gymId: string) {
  return useSubscriptionMutation(gymId, async (body: S["CancelSubscription"]) =>
    unwrap(
      await api.POST("/api/v1/platform/gyms/{gym_id}/subscription/cancel", {
        params: { path: { gym_id: gymId } },
        body,
      }),
    ),
  );
}

export function useResumeSubscription(gymId: string) {
  return useSubscriptionMutation(gymId, async () =>
    unwrap(
      await api.POST("/api/v1/platform/gyms/{gym_id}/subscription/resume", {
        params: { path: { gym_id: gymId } },
      }),
    ),
  );
}

export function useAddOverride(gymId: string) {
  return useSubscriptionMutation(gymId, async (body: S["OverrideCreate"]) => {
    unwrap(
      await api.POST("/api/v1/platform/gyms/{gym_id}/entitlement-overrides", {
        params: { path: { gym_id: gymId } },
        body,
      }),
    );
  });
}

export function useRemoveOverride(gymId: string) {
  return useSubscriptionMutation(gymId, async (overrideId: string) => {
    unwrapEmpty(
      await api.DELETE(
        "/api/v1/platform/gyms/{gym_id}/entitlement-overrides/{override_id}",
        {
          params: { path: { gym_id: gymId, override_id: overrideId } },
        },
      ),
    );
  });
}

// --- gym side ----------------------------------------------------------------------------

export function useMySubscription() {
  return useQuery({
    queryKey: billingKeys.mySubscription,
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/subscription")),
  });
}

export type InvoiceDocument = S["InvoiceDocumentOut"];

/** One invoice with seller/customer details, for the invoice page (platform or the gym's own). */
export function useInvoiceDocument(
  scope: "platform" | "gym",
  invoiceId: string,
) {
  return useQuery({
    queryKey: [scope, "invoice", invoiceId],
    queryFn: async () =>
      scope === "platform"
        ? unwrap(
            await api.GET("/api/v1/platform/invoices/{invoice_id}", {
              params: { path: { invoice_id: invoiceId } },
            }),
          )
        : unwrap(
            await api.GET("/api/v1/gym/invoices/{invoice_id}", {
              params: { path: { invoice_id: invoiceId } },
            }),
          ),
  });
}

export function useSendInvoiceEmail(invoiceId: string) {
  return useMutation({
    mutationFn: async (to?: string) =>
      unwrap(
        await api.POST("/api/v1/platform/invoices/{invoice_id}/send-email", {
          params: { path: { invoice_id: invoiceId } },
          body: { to: to || null },
        }),
      ),
  });
}
