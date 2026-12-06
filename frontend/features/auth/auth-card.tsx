"use client";

import { useSyncExternalStore, type ReactNode } from "react";

export function AuthCard({ title, description, children }: { title: string; description?: ReactNode; children: ReactNode }) {
  return (
    <div className="space-y-6">
      <div className="space-y-2">
        <h1 className="font-display text-3xl font-extrabold tracking-tight">{title}</h1>
        {description && <p className="text-sm text-text-muted">{description}</p>}
      </div>
      {children}
    </div>
  );
}

/** Reads `#token=…` from the URL fragment. Fragments never reach servers or access logs. */
export function readHashToken(): string | null {
  if (typeof window === "undefined") return null;
  const params = new URLSearchParams(window.location.hash.replace(/^#/, ""));
  return params.get("token");
}

let captured: string | null = null;
const noSubscribe = () => () => {};

function snapshot(): string | null {
  const token = readHashToken();
  if (token) captured = token; // survives the fragment being cleared from the address bar
  return captured;
}

/** Token from the URL fragment: undefined while server-rendering, then string | null. */
export function useHashToken(): string | null | undefined {
  return useSyncExternalStore(noSubscribe, snapshot, () => undefined);
}
