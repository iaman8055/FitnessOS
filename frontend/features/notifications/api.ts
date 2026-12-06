"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, unwrapEmpty } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import type { components } from "@/lib/api/generated/schema";

type S = components["schemas"];
export type NotificationItem = S["NotificationOut"];
export type Preferences = S["PreferencesOut"];
export type TypePreference = S["TypePreferenceOut"];
export type ExternalChannel = S["PreferenceItem"]["channel"];
export type TemplatesData = S["MessageTemplatesOut"];
export type NotificationType = S["NotificationTypeOut"];
export type TemplateOverride = S["MessageTemplateOut"];
export type TemplateChannel = TemplateOverride["channel"];
export type TemplateUpdate = S["MessageTemplateUpdate"];
export type Delivery = S["DeliveryOut"];
export type DeliveryStatus = Delivery["status"];

export const notificationError = (e: unknown) => (e instanceof ApiError ? e.detail : "Something went wrong. Try again.");

export const CHANNEL_LABEL: Record<TemplateChannel, string> = { in_app: "In-app", email: "Email", whatsapp: "WhatsApp", push: "Push" };

export const DELIVERY_TONE: Record<DeliveryStatus, "info" | "warning" | "success" | "danger" | "neutral" | "accent"> = {
  queued: "info",
  sending: "info",
  sent: "success",
  delivered: "success",
  read: "accent",
  failed: "danger",
  skipped: "neutral",
};

/** Data carried by a notification (``href`` is where clicking it goes). */
export function notificationHref(n: NotificationItem): string | null {
  const href = (n.data as { href?: unknown } | null)?.href;
  return typeof href === "string" && href.startsWith("/") ? href : null;
}

// --- inbox --------------------------------------------------------------------------------------

const INBOX = ["me", "notifications"] as const;

export function useMyNotifications(refetchInterval = 60_000) {
  return useQuery({
    queryKey: INBOX,
    queryFn: async () => unwrap(await api.GET("/api/v1/me/notifications")),
    refetchInterval,
  });
}

export function useMarkRead() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) =>
      unwrapEmpty(await api.POST("/api/v1/me/notifications/{notification_id}/read", { params: { path: { notification_id: id } } })),
    onSettled: () => void qc.invalidateQueries({ queryKey: INBOX }),
  });
}

export function useReadAll() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () => unwrapEmpty(await api.POST("/api/v1/me/notifications/read-all")),
    onSettled: () => void qc.invalidateQueries({ queryKey: INBOX }),
  });
}

// --- preferences + push -------------------------------------------------------------------------

const PREFS = ["me", "notification-preferences"] as const;

export function usePreferences() {
  return useQuery({ queryKey: PREFS, queryFn: async () => unwrap(await api.GET("/api/v1/me/notification-preferences")) });
}

export function useUpdatePreference() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (item: { type: string; channel: ExternalChannel; enabled: boolean }) =>
      unwrap(await api.PUT("/api/v1/me/notification-preferences", { body: { items: [item] } })),
    onSuccess: (data) => qc.setQueryData(PREFS, data),
  });
}

function b64ToBytes(b64url: string): Uint8Array<ArrayBuffer> {
  const pad = "=".repeat((4 - (b64url.length % 4)) % 4);
  const raw = atob((b64url + pad).replace(/-/g, "+").replace(/_/g, "/"));
  const out = new Uint8Array(new ArrayBuffer(raw.length));
  for (let i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
  return out;
}

export const pushSupported = () =>
  typeof window !== "undefined" && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

async function registration(): Promise<ServiceWorkerRegistration> {
  return (await navigator.serviceWorker.getRegistration("/")) ?? navigator.serviceWorker.register("/sw.js", { scope: "/" });
}

/** This browser's current push subscription, if any. */
export async function currentPushSubscription(): Promise<PushSubscription | null> {
  if (!pushSupported()) return null;
  const reg = await navigator.serviceWorker.getRegistration("/");
  return reg ? reg.pushManager.getSubscription() : null;
}

export function useEnablePush() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (publicKey: string) => {
      if (!pushSupported()) throw new Error("This browser doesn't support push notifications.");
      const permission = await Notification.requestPermission();
      if (permission !== "granted") throw new Error("Notifications are blocked for this site. Allow them in the browser’s site settings.");
      const reg = await registration();
      await navigator.serviceWorker.ready;
      let sub = await reg.pushManager.getSubscription();
      if (!sub) sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64ToBytes(publicKey) });
      const json = sub.toJSON();
      unwrapEmpty(
        await api.POST("/api/v1/me/push-subscriptions", {
          body: {
            endpoint: sub.endpoint,
            keys: { p256dh: json.keys?.p256dh ?? "", auth: json.keys?.auth ?? "" },
            user_agent: navigator.userAgent.slice(0, 200),
          },
        }),
      );
    },
    onSettled: () => void qc.invalidateQueries({ queryKey: PREFS }),
  });
}

export function useDisablePush() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      const sub = await currentPushSubscription();
      if (!sub) return;
      unwrapEmpty(await api.POST("/api/v1/me/push-subscriptions/unsubscribe", { body: { endpoint: sub.endpoint } }));
      await sub.unsubscribe();
    },
    onSettled: () => void qc.invalidateQueries({ queryKey: PREFS }),
  });
}

// --- gym message templates + delivery log -------------------------------------------------------

const GYM = ["gym", "notifications"] as const;

export function useMessageTemplates() {
  return useQuery({ queryKey: [...GYM, "templates"], queryFn: async () => unwrap(await api.GET("/api/v1/gym/message-templates")) });
}

export function useSaveTemplate() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ type, channel, body }: { type: string; channel: TemplateChannel; body: TemplateUpdate }) =>
      unwrapEmpty(await api.PUT("/api/v1/gym/message-templates/{type}/{channel}", { params: { path: { type, channel } }, body })),
    onSuccess: () => void qc.invalidateQueries({ queryKey: [...GYM, "templates"] }),
  });
}

export function useResetTemplate() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ type, channel }: { type: string; channel: TemplateChannel }) =>
      unwrapEmpty(await api.DELETE("/api/v1/gym/message-templates/{type}/{channel}", { params: { path: { type, channel } } })),
    onSuccess: () => void qc.invalidateQueries({ queryKey: [...GYM, "templates"] }),
  });
}

export type DeliveryFilters = { status?: DeliveryStatus; channel?: ExternalChannel; type?: string; page: number };

export function useDeliveries(f: DeliveryFilters) {
  return useQuery({
    queryKey: [...GYM, "deliveries", f],
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/gym/notification-deliveries", { params: { query: { ...f, page_size: 25 } } })),
    placeholderData: keepPreviousData,
    refetchInterval: 30_000,
  });
}

export function useDeliveryStats() {
  return useQuery({
    queryKey: [...GYM, "delivery-stats"],
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/notification-deliveries/stats")),
    refetchInterval: 30_000,
  });
}

export function useRetryDelivery() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) =>
      unwrapEmpty(await api.POST("/api/v1/gym/notification-deliveries/{delivery_id}/retry", { params: { path: { delivery_id: id } } })),
    onSuccess: () => void qc.invalidateQueries({ queryKey: GYM }),
  });
}
