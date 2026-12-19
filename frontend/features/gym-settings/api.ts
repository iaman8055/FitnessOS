"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import type { components } from "@/lib/api/generated/schema";

type S = components["schemas"];
export type GymProfile = S["GymProfileOut"];
export type Branch = S["BranchOut"];
export type BranchCreate = S["BranchCreate"];
export type BranchUpdate = S["BranchUpdate"];
export type GymSettingsPatch = S["GymSettingsPatch"];

const keys = {
  profile: ["gym", "profile"] as const,
  branches: ["gym", "branches"] as const,
};

export function useGymProfile() {
  return useQuery({
    queryKey: keys.profile,
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/profile")),
    // The logo URL is presigned for 5 minutes.
    staleTime: 4 * 60_000,
  });
}

export function useBranches() {
  return useQuery({
    queryKey: keys.branches,
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/branches")),
  });
}

export function useSaveBranch() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (input: {
      id?: string;
      create?: BranchCreate;
      update?: BranchUpdate;
    }) =>
      input.id
        ? unwrap(
            await api.PATCH("/api/v1/gym/branches/{branch_id}", {
              params: { path: { branch_id: input.id } },
              body: input.update!,
            }),
          )
        : unwrap(
            await api.POST("/api/v1/gym/branches", { body: input.create! }),
          ),
    onSuccess: () => void qc.invalidateQueries({ queryKey: keys.branches }),
  });
}

export function useUpdateSettings() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: GymSettingsPatch) =>
      unwrap(await api.PATCH("/api/v1/gym/settings", { body })),
    onSuccess: () => void qc.invalidateQueries({ queryKey: keys.profile }),
  });
}

/** intent → direct PUT to storage → complete → attach as logo. */
export function useUploadLogo() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (file: File) => {
      const intent = unwrap(
        await api.POST("/api/v1/gym/files/upload-intents", {
          body: {
            purpose: "gym_logo",
            content_type: file.type,
            size_bytes: file.size,
            filename: file.name,
          },
        }),
      );
      let put: Response;
      try {
        put = await fetch(intent.upload_url, {
          method: "PUT",
          headers: intent.headers,
          body: file,
        });
      } catch {
        throw new ApiError({
          status: 0,
          code: "UPLOAD_FAILED",
          detail: "Couldn't reach file storage. Try again.",
        });
      }
      if (!put.ok)
        throw new ApiError({
          status: put.status,
          code: "UPLOAD_FAILED",
          detail: "The upload was refused. Try again.",
        });
      unwrap(
        await api.POST("/api/v1/gym/files/{file_id}/complete", {
          params: { path: { file_id: intent.file.id } },
        }),
      );
      return unwrap(
        await api.PUT("/api/v1/gym/profile/logo", {
          body: { file_id: intent.file.id },
        }),
      );
    },
    onSuccess: (profile) => {
      qc.setQueryData(keys.profile, profile);
      void qc.invalidateQueries({ queryKey: ["auth", "me"] });
    },
  });
}

export function useRemoveLogo() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () =>
      unwrap(
        await api.PUT("/api/v1/gym/profile/logo", { body: { file_id: null } }),
      ),
    onSuccess: (profile) => {
      qc.setQueryData(keys.profile, profile);
      void qc.invalidateQueries({ queryKey: ["auth", "me"] });
    },
  });
}

export function useUpdateProfile() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: S["ProfileUpdate"]) =>
      unwrap(await api.PATCH("/api/v1/gym/profile", { body })),
    onSuccess: (profile) => {
      qc.setQueryData(keys.profile, profile);
      void qc.invalidateQueries({ queryKey: ["auth", "me"] });
      void qc.invalidateQueries({ queryKey: ["gym", "dashboard"] });
    },
  });
}

export function useSupportSessions(enabled: boolean) {
  return useQuery({
    queryKey: ["gym", "support-sessions"],
    enabled,
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/support-sessions")),
  });
}
