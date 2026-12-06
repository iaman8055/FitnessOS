/**
 * Typed API client generated from the backend OpenAPI schema (ADR-007).
 * Regenerate types after backend changes:  pnpm typegen   (see scripts/dev.* typegen)
 *
 * Same-origin by design: Nginx (Docker) or Next rewrites (local dev) forward /api to FastAPI,
 * so the refresh-token cookie stays first-party.
 *
 * Auth middleware: attaches the in-memory access token, refreshes it shortly before expiry, and
 * on a 401 TOKEN_EXPIRED refreshes once and replays the request.
 */
import createClient, { type Middleware } from "openapi-fetch";

import { currentToken, refreshTokens, tokenNeedsRefresh } from "@/lib/auth/token-store";

import { ApiError } from "./errors";
import type { paths } from "./generated/schema";

function resolveBaseUrl(): string {
  if (process.env.NEXT_PUBLIC_API_ORIGIN) return process.env.NEXT_PUBLIC_API_ORIGIN;
  // Absolute origin: some fetch implementations (Node/undici) reject relative URLs.
  return typeof window !== "undefined" ? window.location.origin : "";
}

/** Turn transport failures (offline, DNS, CORS) into a typed ApiError instead of a bare TypeError. */
const fetchWithNetworkErrors: typeof fetch = async (input, init) => {
  try {
    return await fetch(input, init);
  } catch (cause) {
    if (cause instanceof DOMException && cause.name === "AbortError") throw cause;
    throw ApiError.from(0, null);
  }
};

// Endpoints that authenticate by cookie or not at all: never attach/refresh a bearer token.
const UNAUTHENTICATED = /\/api\/v1\/auth\/(login|refresh|logout|password\/(forgot|reset)|invitations\/(preview|accept)|signup-config|register-gym)$/;

const replays = new Map<string, Request>();

const authMiddleware: Middleware = {
  async onRequest({ request, id }) {
    if (UNAUTHENTICATED.test(new URL(request.url).pathname)) return request;
    if (tokenNeedsRefresh()) await refreshTokens().catch(() => null);
    const token = currentToken();
    if (token) request.headers.set("Authorization", `Bearer ${token}`);
    replays.set(id, request.clone());
    return request;
  },
  async onResponse({ response, id }) {
    const original = replays.get(id);
    replays.delete(id);
    if (response.status !== 401 || !original) return response;
    const body = (await response.clone().json().catch(() => null)) as { error?: { code?: string } } | null;
    if (body?.error?.code !== "TOKEN_EXPIRED") return response;
    const refreshed = await refreshTokens().catch(() => null);
    if (!refreshed) return response;
    original.headers.set("Authorization", `Bearer ${refreshed.token}`);
    return fetchWithNetworkErrors(original);
  },
  onError({ id }) {
    replays.delete(id);
  },
};

export const api = createClient<paths>({
  baseUrl: resolveBaseUrl(),
  headers: { Accept: "application/json" },
  credentials: "same-origin",
  fetch: fetchWithNetworkErrors,
});
api.use(authMiddleware);

/** Resolve an openapi-fetch result to data or throw a typed ApiError. */
export function unwrap<T>(result: { data?: T; error?: unknown; response: Response }): T {
  if (result.data !== undefined && result.response.ok) {
    return result.data;
  }
  throw ApiError.from(result.response.status, result.error, result.response.headers.get("x-request-id"));
}

/** For endpoints that answer 204 No Content. */
export function unwrapEmpty(result: { error?: unknown; response: Response }): void {
  if (result.response.ok) return;
  throw ApiError.from(result.response.status, result.error, result.response.headers.get("x-request-id"));
}
