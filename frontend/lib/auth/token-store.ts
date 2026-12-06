/**
 * Access token lives in memory only (ADR-005). The refresh token is an httpOnly cookie the
 * browser sends to /api/v1/auth/refresh; JavaScript never sees it.
 *
 * Refresh is single-flight within a tab and serialised across tabs with the Web Locks API, so
 * two tabs never present the same refresh token (which the server would treat as theft).
 */
import { ApiError } from "@/lib/api/errors";
import type { components } from "@/lib/api/generated/schema";

export type TokenResponse = components["schemas"]["TokenResponse"];

type State = { token: string; expiresAt: number; scope: TokenResponse["scope"]; gymId: string | null } | null;

let state: State = null;
let inflight: Promise<State> | null = null;
const listeners = new Set<() => void>();

const REFRESH_SKEW_MS = 30_000;
export const CSRF_HEADER = { "X-FOS-CSRF": "1" } as const;

function emit() {
  for (const fn of listeners) fn();
}

export function subscribe(fn: () => void): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export function setTokens(res: TokenResponse): void {
  state = { token: res.access_token, expiresAt: Date.parse(res.expires_at), scope: res.scope, gymId: res.gym_id ?? null };
  emit();
}

export function clearTokens(): void {
  state = null;
  emit();
}

export function currentToken(): string | null {
  return state?.token ?? null;
}

export function tokenNeedsRefresh(): boolean {
  return state !== null && state.expiresAt - Date.now() < REFRESH_SKEW_MS;
}

function origin(): string {
  return process.env.NEXT_PUBLIC_API_ORIGIN ?? (typeof window !== "undefined" ? window.location.origin : "");
}

async function doRefresh(): Promise<State> {
  let res: Response;
  try {
    res = await fetch(`${origin()}/api/v1/auth/refresh`, {
      method: "POST",
      credentials: "same-origin",
      headers: { Accept: "application/json", ...CSRF_HEADER },
    });
  } catch {
    throw ApiError.from(0, null);
  }
  if (res.status === 401) {
    clearTokens();
    return null;
  }
  const body: unknown = await res.json().catch(() => null);
  if (!res.ok) throw ApiError.from(res.status, body, res.headers.get("x-request-id"));
  setTokens(body as TokenResponse);
  return state;
}

/** Exchange the refresh cookie for a new access token. Resolves to null when signed out. */
export function refreshTokens(): Promise<State> {
  if (inflight) return inflight;
  const run = () => doRefresh();
  inflight = (
    typeof navigator !== "undefined" && "locks" in navigator
      ? (navigator.locks.request("fos-auth-refresh", run) as unknown as Promise<State>)
      : run()
  ).finally(() => {
    inflight = null;
  });
  return inflight as Promise<State>;
}
