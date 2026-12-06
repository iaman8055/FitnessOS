"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";

import { ApiError } from "@/lib/api/errors";
import { AuthProvider } from "@/lib/auth/auth-provider";
import { persistMemberQueries } from "@/lib/offline/snapshot";
import { PwaProvider } from "@/lib/pwa/pwa-provider";

export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 30_000,
            refetchOnWindowFocus: false,
            // Don't retry client errors (4xx); retry transient failures twice.
            retry: (count, error) =>
              !(error instanceof ApiError && error.status >= 400 && error.status < 500) && count < 2,
          },
          // Offline changes are never queued to replay later (ADR-010): fail at once and say so.
          mutations: { networkMode: "always" },
        },
      }),
  );
  useEffect(() => persistMemberQueries(client), [client]);
  return (
    <QueryClientProvider client={client}>
      <AuthProvider>
        <PwaProvider>{children}</PwaProvider>
      </AuthProvider>
    </QueryClientProvider>
  );
}
