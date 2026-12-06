/**
 * Offline snapshot for the member app (Phase 17, ADR-041).
 *
 * A read-only copy of what a member needs at the gym with no signal: their profile, today's
 * workout plan, meal plan days, membership, notifications and PT sessions. Kept in localStorage
 * for ONE signed-in member per device, replaced when someone else signs in, and deleted on
 * sign-out. Nothing written offline is queued (ADR-010): the UI says you're offline instead.
 */
import type { QueryClient, QueryKey } from "@tanstack/react-query";

import type { Me } from "@/lib/auth/routing";

const STORAGE_KEY = "fos:offline:v1";
const MAX_AGE_MS = 14 * 24 * 3600_000;

type Entry = { key: QueryKey; data: unknown; savedAt: number };
export type Snapshot = { userId: string; gymId: string; me: Me; savedAt: number; queries: Record<string, Entry> };

/** Query keys worth keeping offline (prefix match). */
const KEEP: QueryKey[] = [
  ["me", "workout"],
  ["me", "nutrition"],
  ["me", "membership"],
  ["me", "notifications"],
  ["me", "pt-sessions"],
  ["me", "attendance"],
];

const hash = (key: QueryKey) => JSON.stringify(key);

export function isOfflineKey(key: QueryKey): boolean {
  return KEEP.some((prefix) => prefix.every((part, i) => key[i] === part));
}

function storage(): Storage | null {
  try {
    return typeof window !== "undefined" ? window.localStorage : null;
  } catch {
    return null; // private mode / disabled storage
  }
}

export function readSnapshot(): Snapshot | null {
  const raw = storage()?.getItem(STORAGE_KEY);
  if (!raw) return null;
  try {
    const snap = JSON.parse(raw) as Snapshot;
    if (!snap.me || Date.now() - snap.savedAt > MAX_AGE_MS) {
      clearSnapshot();
      return null;
    }
    return snap;
  } catch {
    clearSnapshot();
    return null;
  }
}

function write(snap: Snapshot): void {
  try {
    storage()?.setItem(STORAGE_KEY, JSON.stringify(snap));
  } catch {
    // Quota exceeded: drop the meal-day history first, then give up quietly.
    const trimmed = { ...snap, queries: Object.fromEntries(Object.entries(snap.queries).filter(([, e]) => e.key[1] !== "nutrition")) };
    try {
      storage()?.setItem(STORAGE_KEY, JSON.stringify(trimmed));
    } catch {
      /* offline copy is best effort */
    }
  }
}

export function clearSnapshot(): void {
  storage()?.removeItem(STORAGE_KEY);
}

/** Record the signed-in member. Another person (or gym) replaces the previous snapshot. */
export function rememberMember(me: Me): void {
  if (me.scope !== "tenant" || me.gym?.kind !== "member") return;
  const prev = readSnapshot();
  const same = prev && prev.userId === me.user.id && prev.gymId === me.gym.id;
  write({ userId: me.user.id, gymId: me.gym.id, me, savedAt: Date.now(), queries: same ? prev.queries : {} });
}

export function rememberQuery(key: QueryKey, data: unknown): void {
  const snap = readSnapshot();
  if (!snap || data === undefined) return;
  snap.queries[hash(key)] = { key, data, savedAt: Date.now() };
  // Keep only the last 8 meal days.
  const days = Object.entries(snap.queries)
    .filter(([, e]) => e.key[1] === "nutrition")
    .sort(([, a], [, b]) => b.savedAt - a.savedAt);
  for (const [h] of days.slice(8)) delete snap.queries[h];
  snap.savedAt = Date.now();
  write(snap);
}

/** Put the saved answers back into React Query so screens render them while offline. */
export function seedQueries(client: QueryClient, snap: Snapshot): void {
  for (const e of Object.values(snap.queries)) {
    if (client.getQueryData(e.key) === undefined) client.setQueryData(e.key, e.data, { updatedAt: e.savedAt });
  }
}

/** Mirror successful member queries into the snapshot. Returns the unsubscribe function. */
export function persistMemberQueries(client: QueryClient): () => void {
  return client.getQueryCache().subscribe((event) => {
    if (event.type !== "updated" || event.action.type !== "success") return;
    const { queryKey } = event.query;
    if (isOfflineKey(queryKey)) rememberQuery(queryKey, event.query.state.data);
  });
}

/** When the saved copy of a query was made (for "Saved for offline · 2 h ago"). */
export function savedAt(key: QueryKey): number | null {
  return readSnapshot()?.queries[hash(key)]?.savedAt ?? null;
}
