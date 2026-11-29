/** Client-side representation of the backend error envelope (docs/API_DESIGN.md §4). */

export type FieldError = { field: string; message: string; code: string };

type Envelope = {
  error?: {
    code?: string;
    title?: string;
    detail?: string;
    status?: number;
    request_id?: string | null;
    errors?: FieldError[];
  };
};

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly detail: string;
  readonly requestId: string | null;
  readonly fieldErrors: FieldError[];

  constructor(init: {
    status: number;
    code: string;
    detail: string;
    requestId?: string | null;
    fieldErrors?: FieldError[];
  }) {
    super(`${init.code}: ${init.detail}`);
    this.name = "ApiError";
    this.status = init.status;
    this.code = init.code;
    this.detail = init.detail;
    this.requestId = init.requestId ?? null;
    this.fieldErrors = init.fieldErrors ?? [];
  }

  /** Build from an HTTP status and a (possibly non-JSON / non-envelope) response body. */
  static from(status: number, body: unknown, requestIdHeader?: string | null): ApiError {
    const err = (body as Envelope | null | undefined)?.error;
    if (err && typeof err === "object") {
      return new ApiError({
        status,
        code: err.code ?? "HTTP_ERROR",
        detail: err.detail ?? err.title ?? "Request failed",
        requestId: err.request_id ?? requestIdHeader ?? null,
        fieldErrors: Array.isArray(err.errors) ? err.errors : [],
      });
    }
    return new ApiError({
      status,
      code: status === 0 ? "NETWORK_ERROR" : "HTTP_ERROR",
      detail: status === 0 ? "Can't reach the server." : `Request failed with status ${status}.`,
      requestId: requestIdHeader ?? null,
    });
  }

  get isUnauthenticated(): boolean {
    return this.status === 401;
  }

  get isFeatureLocked(): boolean {
    return this.code === "FEATURE_NOT_IN_PLAN";
  }
}
