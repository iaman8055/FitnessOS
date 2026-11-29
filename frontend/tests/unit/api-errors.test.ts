import { ApiError } from "@/lib/api/errors";

describe("ApiError.from", () => {
  it("parses the backend error envelope", () => {
    const err = ApiError.from(422, {
      error: {
        code: "VALIDATION_FAILED",
        detail: "One or more fields are invalid.",
        request_id: "req-123",
        errors: [{ field: "phone", message: "Must be E.164 format", code: "invalid_format" }],
      },
    });
    expect(err.status).toBe(422);
    expect(err.code).toBe("VALIDATION_FAILED");
    expect(err.requestId).toBe("req-123");
    expect(err.fieldErrors[0]?.field).toBe("phone");
  });

  it("falls back for non-envelope bodies and keeps the header request id", () => {
    const err = ApiError.from(502, "<html>Bad gateway</html>", "hdr-1");
    expect(err.code).toBe("HTTP_ERROR");
    expect(err.requestId).toBe("hdr-1");
  });

  it("flags plan-locked features and auth failures", () => {
    expect(ApiError.from(403, { error: { code: "FEATURE_NOT_IN_PLAN" } }).isFeatureLocked).toBe(true);
    expect(ApiError.from(401, { error: { code: "UNAUTHENTICATED" } }).isUnauthenticated).toBe(true);
  });
});
