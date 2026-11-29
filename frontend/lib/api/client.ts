/**
 * Typed API client generated from the backend OpenAPI schema (ADR-007).
 * Regenerate types after backend changes:  pnpm typegen   (see scripts/dev.* typegen)
 *
 * Same-origin by design: Nginx (Docker) or Next rewrites (local dev) forward /api to FastAPI,
 * so the refresh-token cookie introduced in Phase 2 stays first-party.
 */
import createClient from "openapi-fetch";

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

export const api = createClient<paths>({
  baseUrl: resolveBaseUrl(),
  headers: { Accept: "application/json" },
  fetch: fetchWithNetworkErrors,
});

/** Resolve an openapi-fetch result to data or throw a typed ApiError. */
export function unwrap<T>(result: { data?: T; error?: unknown; response: Response }): T {
  if (result.data !== undefined && result.response.ok) {
    return result.data;
  }
  throw ApiError.from(result.response.status, result.error, result.response.headers.get("x-request-id"));
}
