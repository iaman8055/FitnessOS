"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, useSyncExternalStore, type ReactNode } from "react";

import { api, unwrap, unwrapEmpty } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import { clearSnapshot, readSnapshot, rememberMember, seedQueries } from "@/lib/offline/snapshot";
import { clearTokens, CSRF_HEADER, currentToken, refreshTokens, setTokens, subscribe } from "@/lib/auth/token-store";

import type { Me } from "./routing";

/** "offline": no network at start-up, showing the member's saved copy read-only (ADR-041). */
type Status = "loading" | "authenticated" | "anonymous" | "offline";

type AuthValue = {
  status: Status;
  me: Me | undefined;
  login: (identifier: string, password: string) => Promise<Me>;
  logout: () => Promise<void>;
  logoutEverywhere: () => Promise<void>;
  switchTenant: (gymId: string | null) => Promise<Me>;
  /** Store tokens from another flow (invitation accept) and load the profile. */
  adoptTokens: (tokens: Parameters<typeof setTokens>[0]) => Promise<Me>;
};

const AuthContext = createContext<AuthValue | null>(null);
const ME_KEY = ["auth", "me"] as const;

async function fetchMe(): Promise<Me> {
  return unwrap(await api.GET("/api/v1/auth/me"));
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const token = useSyncExternalStore(subscribe, currentToken, () => null);
  const [bootstrapped, setBootstrapped] = useState(false);
  const [offlineMe, setOfflineMe] = useState<Me | null>(null);

  // On first load the access token is gone (memory only); try the refresh cookie once. With no
  // network, a member who has used the app on this device gets their saved copy instead.
  useEffect(() => {
    let cancelled = false;
    refreshTokens()
      .catch((err: unknown) => {
        const unreachable = err instanceof ApiError && err.status === 0;
        const snap = unreachable ? readSnapshot() : null;
        if (snap && !cancelled) {
          seedQueries(queryClient, snap);
          setOfflineMe(snap.me);
        }
        return null;
      })
      .finally(() => {
        if (!cancelled) setBootstrapped(true);
      });
    return () => {
      cancelled = true;
    };
  }, [queryClient]);

  // Back online after an offline start: sign in properly with the refresh cookie.
  useEffect(() => {
    if (!offlineMe) return;
    const retry = () => {
      refreshTokens()
        .then((s) => {
          if (s === null) clearSnapshot();
          setOfflineMe(null);
        })
        .catch(() => undefined);
    };
    window.addEventListener("online", retry);
    return () => window.removeEventListener("online", retry);
  }, [offlineMe]);

  const meQuery = useQuery({ queryKey: ME_KEY, queryFn: fetchMe, enabled: token !== null, staleTime: 60_000 });

  // Keep the device's offline copy pointed at whoever is signed in.
  useEffect(() => {
    if (meQuery.data) rememberMember(meQuery.data);
  }, [meQuery.data]);

  const status: Status = !bootstrapped || (token !== null && meQuery.isPending)
    ? "loading"
    : token !== null && meQuery.data
      ? "authenticated"
      : offlineMe
        ? "offline"
        : "anonymous";

  const loadMe = useCallback(async () => {
    const me = await fetchMe();
    queryClient.setQueryData(ME_KEY, me);
    return me;
  }, [queryClient]);

  const resetCaches = useCallback(() => {
    // Data from one gym must never be shown under another session.
    queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== "system" });
  }, [queryClient]);

  const login = useCallback(
    async (identifier: string, password: string) => {
      const tokens = unwrap(await api.POST("/api/v1/auth/login", { body: { identifier, password } }));
      resetCaches();
      setTokens(tokens);
      return loadMe();
    },
    [loadMe, resetCaches],
  );

  const adoptTokens = useCallback(
    async (tokens: Parameters<typeof setTokens>[0]) => {
      resetCaches();
      setTokens(tokens);
      return loadMe();
    },
    [loadMe, resetCaches],
  );

  const logout = useCallback(async () => {
    try {
      unwrapEmpty(await api.POST("/api/v1/auth/logout", { headers: CSRF_HEADER }));
    } finally {
      clearTokens();
      clearSnapshot();
      setOfflineMe(null);
      resetCaches();
    }
  }, [resetCaches]);

  const logoutEverywhere = useCallback(async () => {
    try {
      unwrapEmpty(await api.POST("/api/v1/auth/logout-all"));
    } finally {
      clearTokens();
      clearSnapshot();
      setOfflineMe(null);
      resetCaches();
    }
  }, [resetCaches]);

  const switchTenant = useCallback(
    async (gymId: string | null) => {
      const tokens = unwrap(await api.POST("/api/v1/auth/switch-tenant", { body: { gym_id: gymId } }));
      resetCaches();
      setTokens(tokens);
      return loadMe();
    },
    [loadMe, resetCaches],
  );

  const value = useMemo<AuthValue>(
    () => ({ status, me: meQuery.data ?? offlineMe ?? undefined, login, logout, logoutEverywhere, switchTenant, adoptTokens }),
    [status, meQuery.data, offlineMe, login, logout, logoutEverywhere, switchTenant, adoptTokens],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used inside <AuthProvider>");
  return value;
}
