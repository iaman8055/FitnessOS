"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, useSyncExternalStore, type ReactNode } from "react";

import { useAuth } from "@/lib/auth/auth-provider";

/** Chrome/Edge/Android's install event (not in the DOM typings). */
type InstallPromptEvent = Event & { prompt: () => Promise<void>; userChoice: Promise<{ outcome: "accepted" | "dismissed" }> };

type PwaValue = {
  online: boolean;
  /** A new version is installed and waiting; ``applyUpdate`` switches to it and reloads. */
  updateReady: boolean;
  applyUpdate: () => void;
  /** The browser can show its own install dialog (Android / desktop Chromium). */
  canPromptInstall: boolean;
  promptInstall: () => Promise<boolean>;
  standalone: boolean;
  ios: boolean;
};

const PwaContext = createContext<PwaValue | null>(null);

function subscribeOnline(fn: () => void) {
  window.addEventListener("online", fn);
  window.addEventListener("offline", fn);
  return () => {
    window.removeEventListener("online", fn);
    window.removeEventListener("offline", fn);
  };
}

const subscribeNoop = () => () => undefined;
const isStandalone = () =>
  window.matchMedia("(display-mode: standalone)").matches || (navigator as Navigator & { standalone?: boolean }).standalone === true;
const isIos = () => /iphone|ipad|ipod/i.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);

/** Registers the service worker and exposes install / update / connectivity state (ADR-041). */
export function PwaProvider({ children }: { children: ReactNode }) {
  const { status, me } = useAuth();
  const online = useSyncExternalStore(subscribeOnline, () => navigator.onLine, () => true);
  const standalone = useSyncExternalStore(subscribeNoop, isStandalone, () => false);
  const ios = useSyncExternalStore(subscribeNoop, isIos, () => false);
  const [registration, setRegistration] = useState<ServiceWorkerRegistration | null>(null);
  const [updateReady, setUpdateReady] = useState(false);
  const [installEvent, setInstallEvent] = useState<InstallPromptEvent | null>(null);
  const warmed = useRef(false);

  useEffect(() => {
    if (!("serviceWorker" in navigator)) return;
    let cancelled = false;
    const watch = (reg: ServiceWorkerRegistration) => {
      // Only an *update* counts: the first install has no controller to replace.
      if (reg.waiting && navigator.serviceWorker.controller) setUpdateReady(true);
      reg.addEventListener("updatefound", () => {
        const next = reg.installing;
        next?.addEventListener("statechange", () => {
          if (next.state === "installed" && navigator.serviceWorker.controller) setUpdateReady(true);
        });
      });
    };
    navigator.serviceWorker
      .register("/sw.js", { scope: "/" })
      .then((reg) => {
        if (cancelled) return;
        setRegistration(reg);
        watch(reg);
      })
      .catch(() => undefined);
    // Check for a new version when the app comes back to the foreground.
    const onVisible = () => {
      if (document.visibilityState === "visible") void navigator.serviceWorker.getRegistration("/").then((r) => r?.update());
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      cancelled = true;
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, []);

  useEffect(() => {
    const onPrompt = (e: Event) => {
      e.preventDefault(); // show our own button instead of the mini-infobar
      setInstallEvent(e as InstallPromptEvent);
    };
    const onInstalled = () => setInstallEvent(null);
    window.addEventListener("beforeinstallprompt", onPrompt);
    window.addEventListener("appinstalled", onInstalled);
    return () => {
      window.removeEventListener("beforeinstallprompt", onPrompt);
      window.removeEventListener("appinstalled", onInstalled);
    };
  }, []);

  // Once a member is signed in and online, let the worker fetch the member pages for offline use.
  useEffect(() => {
    if (warmed.current || !registration?.active || !online) return;
    if (status !== "authenticated" || me?.gym?.kind !== "member") return;
    warmed.current = true;
    registration.active.postMessage({ type: "WARM" });
  }, [registration, online, status, me]);

  const applyUpdate = useCallback(() => {
    const waiting = registration?.waiting;
    if (!waiting) {
      window.location.reload();
      return;
    }
    navigator.serviceWorker.addEventListener("controllerchange", () => window.location.reload(), { once: true });
    waiting.postMessage({ type: "SKIP_WAITING" });
  }, [registration]);

  const promptInstall = useCallback(async () => {
    if (!installEvent) return false;
    await installEvent.prompt();
    const { outcome } = await installEvent.userChoice;
    setInstallEvent(null);
    return outcome === "accepted";
  }, [installEvent]);

  const value = useMemo<PwaValue>(
    () => ({ online, updateReady, applyUpdate, canPromptInstall: installEvent !== null, promptInstall, standalone, ios }),
    [online, updateReady, applyUpdate, installEvent, promptInstall, standalone, ios],
  );
  return <PwaContext.Provider value={value}>{children}</PwaContext.Provider>;
}

export function usePwa(): PwaValue {
  const value = useContext(PwaContext);
  if (!value) throw new Error("usePwa must be used inside <PwaProvider>");
  return value;
}
