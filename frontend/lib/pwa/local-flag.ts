"use client";

import { useCallback, useSyncExternalStore } from "react";

const EVENT = "fos:local-flag";

function subscribe(fn: () => void) {
  window.addEventListener(EVENT, fn);
  window.addEventListener("storage", fn);
  return () => {
    window.removeEventListener(EVENT, fn);
    window.removeEventListener("storage", fn);
  };
}

function read(key: string): number | null {
  try {
    const v = window.localStorage.getItem(key);
    return v ? Number(v) : null;
  } catch {
    return null;
  }
}

/** A "don't show this again for N days" flag stored on the device. */
export function useSnooze(key: string, days: number): [snoozed: boolean, snooze: () => void] {
  const storageKey = `fos:snooze:${key}`;
  // The snapshot is a boolean (stable between renders); the clock is read outside render.
  const snoozed = useSyncExternalStore(
    subscribe,
    () => (read(storageKey) ?? 0) > Date.now(),
    () => false,
  );
  const snooze = useCallback(() => {
    try {
      window.localStorage.setItem(storageKey, String(Date.now() + days * 86_400_000));
    } catch {
      /* storage disabled: the card just comes back next time */
    }
    window.dispatchEvent(new Event(EVENT));
  }, [storageKey, days]);
  return [snoozed, snooze];
}
