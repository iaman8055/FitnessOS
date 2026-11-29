"use client";

import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import type { components } from "@/lib/api/generated/schema";

export type ReadyResponse = components["schemas"]["ReadyResponse"];

/**
 * Backend readiness. A 503 still carries a ReadyResponse body (degraded checks), which is data
 * to show, not an error; only unreachable/invalid responses throw.
 */
export async function fetchReadiness(): Promise<ReadyResponse> {
  const { data, error, response } = await api.GET("/api/v1/health/ready");
  if (data) return data;
  if (response.status === 503 && error && typeof error === "object" && "checks" in error) {
    return error as ReadyResponse;
  }
  throw ApiError.from(response.status, error, response.headers.get("x-request-id"));
}

export function useReadiness() {
  return useQuery({ queryKey: ["system", "readiness"], queryFn: fetchReadiness, refetchInterval: 15_000 });
}
