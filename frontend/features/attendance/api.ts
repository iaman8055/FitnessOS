"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import type { components } from "@/lib/api/generated/schema";

type S = components["schemas"];
export type Device = S["DeviceOut"];
export type Agent = S["AgentOut"];
export type AttendanceRow = S["AttendanceOut"];
export type Unmapped = S["UnmappedOut"];
export type Enrollment = S["EnrollmentOut"];
export type SyncLog = S["SyncLogOut"];

const KEY = ["gym", "attendance"] as const;
const invalidate = (qc: ReturnType<typeof useQueryClient>) => void qc.invalidateQueries({ queryKey: KEY });

export const attendanceError = (e: unknown) =>
  e instanceof ApiError ? (e.isFeatureLocked ? "Biometric devices aren't included in this gym's plan." : e.detail) : "Something went wrong. Try again.";

async function ok(r: { response: Response; error?: unknown }) {
  if (!r.response.ok) throw ApiError.from(r.response.status, r.error, r.response.headers.get("x-request-id"));
}

export function useAttendanceToday() {
  return useQuery({
    queryKey: [...KEY, "today"],
    refetchInterval: 30_000,
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/attendance/today")),
  });
}

export type AttendanceFilters = { from?: string; to?: string; branchId?: string; memberId?: string; source?: "device" | "manual"; includeVoided?: boolean; page: number };

export function useAttendance(f: AttendanceFilters, refetch = false) {
  return useQuery({
    queryKey: [...KEY, "list", f],
    refetchInterval: refetch ? 30_000 : false,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/gym/attendance", {
          params: {
            query: { from: f.from, to: f.to, branch_id: f.branchId, member_id: f.memberId, source: f.source, include_voided: f.includeVoided, page: f.page, page_size: 50 },
          },
        }),
      ),
  });
}

export function useCheckIn() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: S["CheckInBody"]) => unwrap(await api.POST("/api/v1/gym/attendance/check-ins", { body })),
    onSuccess: () => invalidate(qc),
  });
}

export function useVoidCheckIn() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, reason }: { id: string; reason: string }) =>
      unwrap(await api.POST("/api/v1/gym/attendance/{record_id}/void", { params: { path: { record_id: id } }, body: { reason } })),
    onSuccess: () => invalidate(qc),
  });
}

export function useUnmapped(enabled = true) {
  return useQuery({ queryKey: [...KEY, "unmapped"], enabled, retry: false, queryFn: async () => unwrap(await api.GET("/api/v1/gym/attendance/unmapped")) });
}

export function useResolveUnmapped() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: S["ResolveUnmappedBody"]) => unwrap(await api.POST("/api/v1/gym/attendance/unmapped/resolve", { body })),
    onSuccess: () => invalidate(qc),
  });
}

export function useDevices() {
  return useQuery({ queryKey: [...KEY, "devices"], retry: false, refetchInterval: 60_000, queryFn: async () => unwrap(await api.GET("/api/v1/gym/devices")) });
}

export function useSaveDevice() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, body }: { id?: string; body: S["DeviceCreate"] | S["DeviceUpdate"] }) =>
      id
        ? unwrap(await api.PATCH("/api/v1/gym/devices/{device_id}", { params: { path: { device_id: id } }, body: body as S["DeviceUpdate"] }))
        : unwrap(await api.POST("/api/v1/gym/devices", { body: body as S["DeviceCreate"] })),
    onSuccess: () => invalidate(qc),
  });
}

export function useAgents() {
  return useQuery({ queryKey: [...KEY, "agents"], retry: false, refetchInterval: 60_000, queryFn: async () => unwrap(await api.GET("/api/v1/gym/attendance-agents")) });
}

export function useCreateAgent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: S["AgentCreate"]) => unwrap(await api.POST("/api/v1/gym/attendance-agents", { body })),
    onSuccess: () => invalidate(qc),
  });
}

export function useRotateAgent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) => unwrap(await api.POST("/api/v1/gym/attendance-agents/{agent_id}/rotate-credentials", { params: { path: { agent_id: id } } })),
    onSuccess: () => invalidate(qc),
  });
}

export function useUpdateAgent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, body }: { id: string; body: S["AgentUpdate"] }) =>
      unwrap(await api.PATCH("/api/v1/gym/attendance-agents/{agent_id}", { params: { path: { agent_id: id } }, body })),
    onSuccess: () => invalidate(qc),
  });
}

export function useSyncLogs(target: { deviceId?: string; agentId?: string } | null) {
  return useQuery({
    queryKey: [...KEY, "logs", target],
    enabled: Boolean(target),
    queryFn: async () =>
      target?.deviceId
        ? unwrap(await api.GET("/api/v1/gym/devices/{device_id}/sync-logs", { params: { path: { device_id: target.deviceId } } }))
        : unwrap(await api.GET("/api/v1/gym/attendance-agents/{agent_id}/sync-logs", { params: { path: { agent_id: target!.agentId! } } })),
  });
}

export function useEnrollments(f: { deviceId?: string; memberId?: string }, enabled = true) {
  return useQuery({
    queryKey: [...KEY, "enrollments", f],
    enabled,
    retry: false,
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/enrollments", { params: { query: { device_id: f.deviceId, member_id: f.memberId } } })),
  });
}

export function useEnroll() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: S["EnrollmentCreate"]) => unwrap(await api.POST("/api/v1/gym/enrollments", { body })),
    onSuccess: () => invalidate(qc),
  });
}

export function useUnenroll() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) => ok(await api.DELETE("/api/v1/gym/enrollments/{enrollment_id}", { params: { path: { enrollment_id: id } } })),
    onSuccess: () => invalidate(qc),
  });
}

export function useMyAttendance() {
  return useQuery({ queryKey: ["me", "attendance"], queryFn: async () => unwrap(await api.GET("/api/v1/me/attendance")) });
}

export const HEALTH: Record<Device["health"], { label: string; tone: "success" | "warning" | "neutral" | "danger" }> = {
  online: { label: "Online", tone: "success" },
  stale: { label: "Not seen recently", tone: "warning" },
  never_seen: { label: "Never connected", tone: "neutral" },
  disabled: { label: "Disabled", tone: "neutral" },
};

export function isoToday(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export function timeOf(iso: string): string {
  return new Date(iso).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
}
