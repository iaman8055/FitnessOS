"use client";

import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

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

export function useGyms(params: {
  q?: string;
  status?: GymStatus;
  page: number;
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
    mutationFn: async (body: { full_name: string; email: string }) =>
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
