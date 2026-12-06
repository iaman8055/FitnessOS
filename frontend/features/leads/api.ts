"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import type { components } from "@/lib/api/generated/schema";

type S = components["schemas"];
export type Lead = S["LeadOut"];
export type LeadDetail = S["LeadDetailOut"];
export type Followup = S["FollowupOut"];
export type Activity = S["ActivityOut"];
export type Pipeline = S["PipelineOut"];
export type Assignee = S["AssigneeOut"];
export type LeadStatus = Lead["status"];
export type EditableStatus = NonNullable<S["LeadUpdate"]["status"]>;
export type LeadSource = Lead["source"];
export type Channel = Followup["channel"];
export type ConvertBody = S["ConvertBody"];

const KEY = ["gym", "leads"] as const;
const invalidate = (qc: ReturnType<typeof useQueryClient>) => {
  void qc.invalidateQueries({ queryKey: KEY });
  void qc.invalidateQueries({ queryKey: ["gym", "whatsapp"] });
};

export const leadError = (e: unknown) =>
  e instanceof ApiError ? (e.isFeatureLocked ? "WhatsApp isn't included in this gym's plan." : e.detail) : "Something went wrong. Try again.";

export const STATUS_LABEL: Record<LeadStatus, string> = {
  new: "New",
  contacted: "Contacted",
  visit_scheduled: "Visit booked",
  interested: "Interested",
  follow_up: "Follow up later",
  converted: "Joined",
  lost: "Lost",
};
export const STATUS_TONE: Record<LeadStatus, "info" | "warning" | "success" | "danger" | "neutral" | "accent"> = {
  new: "info",
  contacted: "neutral",
  visit_scheduled: "accent",
  interested: "warning",
  follow_up: "neutral",
  converted: "success",
  lost: "danger",
};
export const EDITABLE: EditableStatus[] = ["new", "contacted", "visit_scheduled", "interested", "follow_up", "lost"];
export const SOURCE_LABEL: Record<LeadSource, string> = {
  walk_in: "Walk-in",
  phone_call: "Phone call",
  whatsapp: "WhatsApp",
  website: "Website",
  referral: "Referral",
  social_media: "Social media",
  other: "Other",
};
export const CHANNEL_LABEL: Record<Channel, string> = {
  call: "Call",
  whatsapp: "WhatsApp",
  visit: "Visit",
  sms: "SMS",
  email: "Email",
  other: "Other",
};
export const LOST_REASONS = ["Too expensive", "Joined another gym", "Location too far", "Timings don't suit", "Not interested anymore", "No response"];

export type LeadFilters = {
  q?: string;
  status?: LeadStatus[];
  source?: LeadSource;
  mine?: boolean;
  due?: "overdue" | "today" | "none";
  page: number;
};

export function useLeads(f: LeadFilters) {
  return useQuery({
    queryKey: [...KEY, "list", f],
    placeholderData: keepPreviousData,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/gym/leads", {
          params: {
            query: { q: f.q || undefined, status: f.status?.length ? f.status : undefined, source: f.source, mine: f.mine || undefined, due: f.due, page: f.page, page_size: 25 },
          },
        }),
      ),
  });
}

export function usePipeline(mine: boolean) {
  return useQuery({
    queryKey: [...KEY, "pipeline", mine],
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/leads/pipeline", { params: { query: { mine } } })),
    refetchInterval: 60_000,
  });
}

export function useFollowups(window: "due" | "week", mine: boolean) {
  return useQuery({
    queryKey: [...KEY, "followups", window, mine],
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/leads/followups", { params: { query: { window, mine } } })),
    refetchInterval: 60_000,
  });
}

export function useAssignees() {
  return useQuery({
    queryKey: [...KEY, "assignees"],
    staleTime: 5 * 60_000,
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/leads/assignees")),
  });
}

export function useLead(id: string) {
  return useQuery({
    queryKey: [...KEY, "detail", id],
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/leads/{lead_id}", { params: { path: { lead_id: id } } })),
  });
}

/** Writes that return the lead detail: seed the cache and refresh lists. */
function useLeadWrite<T>(fn: (input: T) => Promise<LeadDetail>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (d) => {
      qc.setQueryData([...KEY, "detail", d.id], d);
      invalidate(qc);
      void qc.invalidateQueries({ queryKey: ["gym", "dashboard"] });
    },
  });
}

export function useCreateLead() {
  return useLeadWrite(async (body: S["LeadCreate"]) => unwrap(await api.POST("/api/v1/gym/leads", { body })));
}

export function useUpdateLead(id: string) {
  return useLeadWrite(async (body: S["LeadUpdate"]) => unwrap(await api.PATCH("/api/v1/gym/leads/{lead_id}", { params: { path: { lead_id: id } }, body })));
}

export function useAddLeadNote(id: string) {
  return useLeadWrite(async (body: string) => unwrap(await api.POST("/api/v1/gym/leads/{lead_id}/notes", { params: { path: { lead_id: id } }, body: { body } })));
}

export function useAddFollowup(id: string) {
  return useLeadWrite(async (body: S["FollowupCreate"]) =>
    unwrap(await api.POST("/api/v1/gym/leads/{lead_id}/followups", { params: { path: { lead_id: id } }, body })),
  );
}

export function useCompleteFollowup() {
  return useLeadWrite(async ({ leadId, id, body }: { leadId: string; id: string; body: S["FollowupComplete"] }) =>
    unwrap(await api.POST("/api/v1/gym/leads/{lead_id}/followups/{followup_id}/complete", { params: { path: { lead_id: leadId, followup_id: id } }, body })),
  );
}

export function useCancelFollowup() {
  return useLeadWrite(async ({ leadId, id }: { leadId: string; id: string }) =>
    unwrap(await api.POST("/api/v1/gym/leads/{lead_id}/followups/{followup_id}/cancel", { params: { path: { lead_id: leadId, followup_id: id } } })),
  );
}

export function useConvertLead(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: ConvertBody) => unwrap(await api.POST("/api/v1/gym/leads/{lead_id}/convert", { params: { path: { lead_id: id } }, body })),
    onSuccess: () => {
      invalidate(qc);
      for (const k of ["members", "payments", "reports", "dashboard", "trainers"]) void qc.invalidateQueries({ queryKey: ["gym", k] });
    },
  });
}

/** "2026-12-08T10:30" for <input type=datetime-local>, n days from now at the given hour. */
export function localInputAt(daysFromNow: number, hour = 10): string {
  const d = new Date();
  d.setDate(d.getDate() + daysFromNow);
  d.setHours(hour, 0, 0, 0);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
