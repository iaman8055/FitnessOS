"use client";

import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { api, unwrap } from "@/lib/api/client";
import type { components } from "@/lib/api/generated/schema";

type S = components["schemas"];
export type GymOut = S["GymOut"];
export type GymDetail = S["GymDetailOut"];
export type GymCreate = S["GymCreate"];
export type GymUpdate = S["GymUpdate"];
export type Dashboard = S["DashboardOut"];
export type Activity = S["PlatformActivityOut"];
export type GymStatus = GymOut["status"];

export const platformKeys = {
  dashboard: ["platform", "dashboard"] as const,
  gyms: (params: object) => ["platform", "gyms", params] as const,
  gym: (id: string) => ["platform", "gym", id] as const,
  activity: (params: object) => ["platform", "activity", params] as const,
};

export function useDashboard() {
  return useQuery({
    queryKey: platformKeys.dashboard,
    queryFn: async () => unwrap(await api.GET("/api/v1/platform/dashboard")),
  });
}

export type GymSort =
  | "created_at"
  | "name"
  | "status"
  | "owner"
  | "plan"
  | "plan_ends_at"
  | "members"
  | "online";

export function useGyms(params: {
  q?: string;
  status?: GymStatus;
  page: number;
  sort?: GymSort;
  order?: "asc" | "desc";
}) {
  return useQuery({
    queryKey: platformKeys.gyms(params),
    placeholderData: keepPreviousData,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/platform/gyms", {
          params: {
            query: {
              q: params.q || undefined,
              status: params.status,
              page: params.page,
              page_size: 25,
              sort: params.sort,
              order: params.order,
            },
          },
        }),
      ),
  });
}

export function useGym(id: string) {
  return useQuery({
    queryKey: platformKeys.gym(id),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/platform/gyms/{gym_id}", {
          params: { path: { gym_id: id } },
        }),
      ),
  });
}

export function useActivity(params: {
  gymId?: string;
  page: number;
  platformOnly?: boolean;
}) {
  return useQuery({
    queryKey: platformKeys.activity(params),
    placeholderData: keepPreviousData,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/platform/activity", {
          params: {
            query: {
              gym_id: params.gymId,
              page: params.page,
              page_size: 25,
              platform_only: params.platformOnly ?? false,
            },
          },
        }),
      ),
  });
}

function useInvalidateGym(id?: string) {
  const qc = useQueryClient();
  return (detail?: GymDetail) => {
    if (id && detail) qc.setQueryData(platformKeys.gym(id), detail);
    void qc.invalidateQueries({ queryKey: ["platform"] });
  };
}

export function useCreateGym() {
  const done = useInvalidateGym();
  return useMutation({
    mutationFn: async (body: GymCreate) =>
      unwrap(await api.POST("/api/v1/platform/gyms", { body })),
    onSuccess: () => done(),
  });
}

export function useUpdateGym(id: string) {
  const done = useInvalidateGym(id);
  return useMutation({
    mutationFn: async (body: GymUpdate) =>
      unwrap(
        await api.PATCH("/api/v1/platform/gyms/{gym_id}", {
          params: { path: { gym_id: id } },
          body,
        }),
      ),
    onSuccess: done,
  });
}

export function useSetGymStatus(id: string) {
  const done = useInvalidateGym(id);
  return useMutation({
    mutationFn: async ({
      suspend,
      reason,
    }: {
      suspend: boolean;
      reason: string;
    }) =>
      unwrap(
        suspend
          ? await api.POST("/api/v1/platform/gyms/{gym_id}/suspend", {
              params: { path: { gym_id: id } },
              body: { reason },
            })
          : await api.POST("/api/v1/platform/gyms/{gym_id}/reactivate", {
              params: { path: { gym_id: id } },
              body: { reason },
            }),
      ),
    onSuccess: done,
  });
}

export function useInviteOwner(id: string) {
  const done = useInvalidateGym(id);
  return useMutation({
    mutationFn: async (body: {
      full_name: string;
      email: string;
      phone: string;
    }) =>
      unwrap(
        await api.POST("/api/v1/platform/gyms/{gym_id}/owner-invitations", {
          params: { path: { gym_id: id } },
          body,
        }),
      ),
    onSuccess: () => done(),
  });
}

export function startSupportSession(id: string, body: S["SupportStart"]) {
  return api
    .POST("/api/v1/platform/gyms/{gym_id}/support-session", {
      params: { path: { gym_id: id } },
      body,
    })
    .then(unwrap);
}

export const LOGO_TYPES = ["image/png", "image/jpeg", "image/webp"];
export const LOGO_MAX_BYTES = 2 * 1024 * 1024;

/** A client-side check that mirrors the server's, for an early, friendly message. */
export function logoProblem(file: File): string | null {
  if (!LOGO_TYPES.includes(file.type))
    return "Choose a PNG, JPEG or WebP image.";
  if (file.size > LOGO_MAX_BYTES) return "The logo must be 2 MB or smaller.";
  return null;
}

/** Upload a gym's logo as the raw request body (platform admin). */
export async function uploadGymLogo(
  id: string,
  file: File,
): Promise<GymDetail> {
  return unwrap(
    await api.PUT("/api/v1/platform/gyms/{gym_id}/logo", {
      params: { path: { gym_id: id } },
      headers: { "Content-Type": file.type },
      body: file as unknown as never,
      bodySerializer: (b: unknown) => b as BodyInit,
    }),
  );
}

export function useUploadGymLogo(id: string) {
  const done = useInvalidateGym(id);
  return useMutation({
    mutationFn: (file: File) => uploadGymLogo(id, file),
    onSuccess: done,
  });
}

export function useRemoveGymLogo(id: string) {
  const done = useInvalidateGym(id);
  return useMutation({
    mutationFn: async () =>
      unwrap(
        await api.DELETE("/api/v1/platform/gyms/{gym_id}/logo", {
          params: { path: { gym_id: id } },
        }),
      ),
    onSuccess: done,
  });
}

/** Web address rules shared with the API: lowercase letters/digits, single - or _ between words. */
export const SLUG_PATTERN = /^[a-z0-9]+([_-][a-z0-9]+)*$/;

/** Typing-friendly clean-up: lowercase, spaces become "-", anything else not allowed is dropped. */
export function cleanSlugInput(value: string): string {
  return value
    .toLowerCase()
    .replace(/\s+/g, "-")
    .replace(/[^a-z0-9_-]/g, "")
    .slice(0, 63);
}

function useDebounced<T>(value: T, ms: number): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setDebounced(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return debounced;
}

/** Live "is this web address free?" check (debounced). Skipped until the value looks valid. */
export function useSlugCheck(slug: string, excludeGymId?: string) {
  const value = useDebounced(slug.trim(), 400);
  const enabled = value.length >= 2 && SLUG_PATTERN.test(value);
  const query = useQuery({
    queryKey: ["platform", "slug-check", value, excludeGymId ?? null],
    enabled,
    staleTime: 10_000,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/platform/gyms/slug-check", {
          params: {
            query: { slug: value, exclude_gym_id: excludeGymId ?? null },
          },
        }),
      ),
  });
  const settled = value === slug.trim();
  return {
    checking: enabled && (!settled || query.isFetching),
    available: enabled && settled ? query.data?.available : undefined,
    message: enabled && settled ? query.data?.message : undefined,
  };
}

/** Re-send an owner invitation with a fresh link (optionally to a corrected email). */
export function useResendOwnerInvitation(gymId: string) {
  const done = useInvalidateGym(gymId);
  return useMutation({
    mutationFn: async ({
      invitationId,
      email,
    }: {
      invitationId: string;
      email?: string;
    }) =>
      unwrap(
        await api.POST(
          "/api/v1/platform/gyms/{gym_id}/owner-invitations/{invitation_id}/resend",
          {
            params: { path: { gym_id: gymId, invitation_id: invitationId } },
            body: { email: email || null },
          },
        ),
      ),
    onSuccess: () => done(),
  });
}
