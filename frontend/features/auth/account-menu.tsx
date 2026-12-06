"use client";

import { ArrowLeftRight, LogOut, MonitorSmartphone } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { useAuth } from "@/lib/auth/auth-provider";
import { cn } from "@/lib/utils";

function initials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase())
    .join("");
}

/** Avatar button with the signed-in identity, gym switching and sign-out. */
export function AccountMenu({ tone = "light" }: { tone?: "light" | "dark" }) {
  const { me, logout, logoutEverywhere } = useAuth();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  if (!me) return null;
  const canSwitch = me.memberships.length + (me.user.is_platform_admin ? 1 : 0) > 1;
  const signOut = async (everywhere: boolean) => {
    setOpen(false);
    await (everywhere ? logoutEverywhere() : logout()).catch(() => undefined);
    router.replace("/login");
  };

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`Account menu for ${me.user.full_name}`}
        className={cn(
          "flex size-9 items-center justify-center rounded-full text-xs font-bold",
          tone === "dark" ? "bg-graphite-2 text-cloud" : "bg-obsidian text-cloud",
        )}
      >
        {initials(me.user.full_name) || "?"}
      </button>
      {open && (
        <div
          role="menu"
          className="absolute right-0 top-11 z-50 w-64 overflow-hidden rounded-lg border border-border bg-surface text-text shadow-lg"
        >
          <div className="border-b border-border px-4 py-3">
            <p className="truncate text-sm font-semibold">{me.user.full_name}</p>
            <p className="truncate text-xs text-text-muted">{me.user.email ?? me.user.phone}</p>
            <p className="mt-1 truncate text-xs text-text-muted">
              {me.scope === "platform" ? "Platform console" : (me.gym?.name ?? "No gym selected")}
            </p>
          </div>
          {canSwitch && (
            <MenuItem icon={ArrowLeftRight} onClick={() => router.push("/select-gym")}>
              Switch gym
            </MenuItem>
          )}
          <MenuItem icon={LogOut} onClick={() => void signOut(false)}>
            Sign out
          </MenuItem>
          <MenuItem icon={MonitorSmartphone} onClick={() => void signOut(true)}>
            Sign out on all devices
          </MenuItem>
        </div>
      )}
    </div>
  );
}

function MenuItem({ icon: Icon, onClick, children }: { icon: typeof LogOut; onClick: () => void; children: string }) {
  return (
    <button
      type="button"
      role="menuitem"
      onClick={onClick}
      className="flex w-full items-center gap-2 px-4 py-2.5 text-left text-sm hover:bg-surface-muted"
    >
      <Icon aria-hidden className="size-4 text-text-muted" />
      {children}
    </button>
  );
}
