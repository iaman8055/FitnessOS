"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, unwrapEmpty } from "@/lib/api/client";
import type { components } from "@/lib/api/generated/schema";

type S = components["schemas"];
export type WaAccount = S["AccountOut"];
export type WaTemplate = S["TemplateOut"];
export type Conversation = S["ConversationOut"];
export type ConversationDetail = S["ConversationDetailOut"];
export type WaMessage = S["MessageOut"];
export type SendRules = S["SendRules"];
export type SendBody = S["SendBody"];

const KEY = ["gym", "whatsapp"] as const;
const invalidate = (qc: ReturnType<typeof useQueryClient>) => {
  void qc.invalidateQueries({ queryKey: KEY });
  void qc.invalidateQueries({ queryKey: ["gym", "leads"] });
};

export function useWaAccount(enabled = true) {
  return useQuery({
    queryKey: [...KEY, "account"],
    enabled,
    retry: false,
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/whatsapp/account")),
  });
}

export function useConnectWa() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: S["AccountConnect"]) => unwrap(await api.PUT("/api/v1/gym/whatsapp/account", { body })),
    onSuccess: () => invalidate(qc),
  });
}

export function useDisconnectWa() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () => unwrap(await api.DELETE("/api/v1/gym/whatsapp/account")),
    onSuccess: () => invalidate(qc),
  });
}

export function useTemplates(approvedOnly = true, enabled = true) {
  return useQuery({
    queryKey: [...KEY, "templates", approvedOnly],
    enabled,
    retry: false,
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/whatsapp/templates", { params: { query: { approved_only: approvedOnly } } })),
  });
}

export function useSyncTemplates() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () => unwrap(await api.POST("/api/v1/gym/whatsapp/templates/sync")),
    onSuccess: () => invalidate(qc),
  });
}

export function useConversations(params: { q?: string; unreadOnly?: boolean }) {
  return useQuery({
    queryKey: [...KEY, "conversations", params],
    retry: false,
    refetchInterval: 15_000,
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/gym/whatsapp/conversations", { params: { query: { q: params.q || undefined, unread_only: params.unreadOnly || undefined } } })),
  });
}

export function useConversation(id: string | null) {
  return useQuery({
    queryKey: [...KEY, "conversation", id],
    enabled: id !== null,
    refetchInterval: 10_000,
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/whatsapp/conversations/{conversation_id}", { params: { path: { conversation_id: id! } } })),
  });
}

export function useLeadConversation(leadId: string, enabled = true) {
  return useQuery({
    queryKey: [...KEY, "lead", leadId],
    enabled,
    retry: false,
    refetchInterval: 10_000,
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/leads/{lead_id}/conversation", { params: { path: { lead_id: leadId } } })),
  });
}

export function useMarkRead() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) =>
      unwrapEmpty(await api.POST("/api/v1/gym/whatsapp/conversations/{conversation_id}/read", { params: { path: { conversation_id: id } } })),
    onSuccess: () => invalidate(qc),
  });
}

/** Send to a conversation (inbox) or to an enquiry (creates the conversation if needed). */
export function useSendMessage(target: { conversationId: string } | { leadId: string }) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: SendBody) =>
      "leadId" in target
        ? unwrap(await api.POST("/api/v1/gym/leads/{lead_id}/messages", { params: { path: { lead_id: target.leadId } }, body }))
        : unwrap(await api.POST("/api/v1/gym/whatsapp/conversations/{conversation_id}/messages", { params: { path: { conversation_id: target.conversationId } }, body })),
    onSettled: () => invalidate(qc),
  });
}

export function useSimulateInbound() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: S["SimulateInbound"]) => unwrapEmpty(await api.POST("/api/v1/gym/whatsapp/simulate-inbound", { body })),
    onSuccess: () => invalidate(qc),
  });
}
