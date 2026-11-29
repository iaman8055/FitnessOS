import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import type { ReactNode } from "react";

import { ReadinessPanel } from "@/features/system/readiness-panel";

function wrapper({ children }: { children: ReactNode }) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

function mockFetch(status: number, body: unknown) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      new Response(JSON.stringify(body), {
        status,
        headers: { "content-type": "application/json", "x-request-id": "req-abc" },
      }),
    ),
  );
}

const check = (status: string) => ({ status, latency_ms: 4, age_seconds: null, error: null });

afterEach(() => vi.unstubAllGlobals());

describe("ReadinessPanel", () => {
  it("shows operational state from the real response shape", async () => {
    mockFetch(200, {
      status: "ok",
      version: "0.1.0",
      environment: "development",
      checks: { database: check("ok"), redis: check("ok"), storage: check("ok"), worker: check("ok") },
    });
    render(<ReadinessPanel />, { wrapper });
    expect(await screen.findByText("All systems operational")).toBeInTheDocument();
    expect(screen.getByText("Database (PostgreSQL)")).toBeInTheDocument();
  });

  it("treats a 503 with checks as degraded data, not an error", async () => {
    mockFetch(503, {
      status: "degraded",
      version: "0.1.0",
      environment: "development",
      checks: { database: { ...check("fail"), error: "ConnectionRefused" }, redis: check("ok"), storage: check("ok"), worker: check("unknown") },
    });
    render(<ReadinessPanel />, { wrapper });
    expect(await screen.findByText("Some systems are degraded")).toBeInTheDocument();
    expect(screen.getByText("ConnectionRefused")).toBeInTheDocument();
  });

  it("shows an actionable error with the request id when the API is unreachable", async () => {
    mockFetch(502, "Bad gateway");
    render(<ReadinessPanel />, { wrapper });
    expect(await screen.findByRole("alert")).toHaveTextContent("Can't reach the API");
    expect(screen.getByText("req-abc")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /try again/i })).toBeInTheDocument();
  });
});
