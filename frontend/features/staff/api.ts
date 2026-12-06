"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, unwrapEmpty } from "@/lib/api/client";
import type { components } from "@/lib/api/generated/schema";

type S = components["schemas"];
export type Staff = S["StaffOut"];
export type Role = S["RoleOut"];
export type Permission = S["PermissionOut"];
export type Invitation = S["InvitationOut"];

const keys = {
  staff: (p: object) => ["gym", "staff", p] as const,
  roles: ["gym", "roles"] as const,
  permissions: ["gym", "permissions"] as const,
  invitations: (p: object) => ["gym", "invitations", p] as const,
};

export function useStaff(params: { q?: string; page: number }) {
  return useQuery({
    queryKey: keys.staff(params),
    placeholderData: keepPreviousData,
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/gym/staff", { params: { query: { q: params.q || undefined, page: params.page, page_size: 25 } } })),
  });
}

export function useRoles(enabled = true) {
  return useQuery({ queryKey: keys.roles, enabled, queryFn: async () => unwrap(await api.GET("/api/v1/gym/roles")) });
}

export function usePermissionCatalog(enabled = true) {
  return useQuery({
    queryKey: keys.permissions,
    enabled,
    staleTime: Infinity,
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/permissions")),
  });
}

export function useInvitations(params: { status?: "pending" | "accepted" | "revoked"; page: number }, enabled = true) {
  return useQuery({
    queryKey: keys.invitations(params),
    enabled,
    placeholderData: keepPreviousData,
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/gym/invitations", { params: { query: { status: params.status, page: params.page, page_size: 25 } } })),
  });
}

function useGymMutation<T, R>(fn: (input: T) => Promise<R>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => {
      for (const k of ["staff", "roles", "invitations", "dashboard"]) void qc.invalidateQueries({ queryKey: ["gym", k] });
    },
  });
}

export function useInvite() {
  return useGymMutation(async (body: S["InvitationCreate"]) => unwrap(await api.POST("/api/v1/gym/invitations", { body })));
}

export function useRevokeInvitation() {
  return useGymMutation(async (id: string) =>
    unwrap(await api.POST("/api/v1/gym/invitations/{invitation_id}/revoke", { params: { path: { invitation_id: id } } })),
  );
}

export function useUpdateStaff() {
  return useGymMutation(async ({ id, body }: { id: string; body: S["StaffUpdate"] }) =>
    unwrap(await api.PATCH("/api/v1/gym/staff/{gym_user_id}", { params: { path: { gym_user_id: id } }, body })),
  );
}

export function useSetStaffActive() {
  return useGymMutation(async ({ id, active }: { id: string; active: boolean }) =>
    unwrap(
      active
        ? await api.POST("/api/v1/gym/staff/{gym_user_id}/enable", { params: { path: { gym_user_id: id } } })
        : await api.POST("/api/v1/gym/staff/{gym_user_id}/disable", { params: { path: { gym_user_id: id } } }),
    ),
  );
}

export function useSaveRole() {
  return useGymMutation(async ({ id, body }: { id?: string; body: S["RoleCreate"] }) =>
    id
      ? unwrap(await api.PATCH("/api/v1/gym/roles/{role_id}", { params: { path: { role_id: id } }, body }))
      : unwrap(await api.POST("/api/v1/gym/roles", { body })),
  );
}

export function useDeleteRole() {
  return useGymMutation(async (id: string) =>
    unwrapEmpty(await api.DELETE("/api/v1/gym/roles/{role_id}", { params: { path: { role_id: id } } })),
  );
}
