"use client";

import { Bell } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { Skeleton } from "@/components/ui/skeleton";
import { formatRelative } from "@/lib/format";
import { cn } from "@/lib/utils";

import { notificationHref, useMarkRead, useMyNotifications, useReadAll, type NotificationItem } from "./api";

/** One list for the bell, the member home and the staff notifications page. Clicking an unread
 * item marks it read and follows its link. */
export function NotificationList({ items, limit, tone = "light", onNavigate }: { items: NotificationItem[]; limit?: number; tone?: "light" | "dark"; onNavigate?: () => void }) {
  const router = useRouter();
  const markRead = useMarkRead();
  const shown = limit ? items.slice(0, limit) : items;
  if (shown.length === 0) return <p className="py-6 text-center text-sm text-text-muted">No notifications yet.</p>;
  return (
    <ul className="space-y-2">
      {shown.map((n) => {
        const href = notificationHref(n);
        const open = () => {
          if (!n.read_at) markRead.mutate(n.id);
          if (href) {
            onNavigate?.();
            router.push(href);
          }
        };
        return (
          <li key={n.id}>
            <button
              type="button"
              onClick={open}
              className={cn(
                "w-full rounded-lg border p-3 text-left transition-colors",
                tone === "dark" ? "border-border hover:bg-graphite" : "border-border hover:bg-surface-muted",
                !n.read_at && (tone === "dark" ? "border-lime/40 bg-graphite" : "border-info/40 bg-info/5"),
              )}
            >
              <p className="flex items-start gap-2 text-sm font-semibold">
                {!n.read_at && <span aria-label="Unread" className="mt-1.5 size-2 shrink-0 rounded-full bg-info" />}
                <span>{n.title}</span>
              </p>
              <p className="mt-0.5 line-clamp-3 whitespace-pre-line text-sm text-text-muted">{n.body}</p>
              <p className="mt-1 text-xs text-text-muted">{formatRelative(n.created_at)}</p>
            </button>
          </li>
        );
      })}
    </ul>
  );
}

/** Header bell for the gym and trainer consoles. */
export function NotificationBell({ settingsHref }: { settingsHref: string }) {
  const { data } = useMyNotifications();
  const readAll = useReadAll();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const unread = data?.unread ?? 0;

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

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        aria-label={unread ? `Notifications, ${unread} unread` : "Notifications"}
        aria-expanded={open}
        onClick={() => setOpen((x) => !x)}
        className="relative inline-flex size-9 items-center justify-center rounded-md text-text hover:bg-surface-muted"
      >
        <Bell className="size-5" aria-hidden />
        {unread > 0 && (
          <span className="absolute -right-0.5 -top-0.5 min-w-4 rounded-full bg-danger px-1 text-center text-[10px] font-bold leading-4 text-white">
            {unread > 99 ? "99+" : unread}
          </span>
        )}
      </button>
      {open && (
        <div role="dialog" aria-label="Notifications" className="absolute right-0 top-11 z-40 w-[22rem] max-w-[calc(100vw-2rem)] rounded-lg border border-border bg-surface p-3 shadow-xl">
          <div className="mb-2 flex items-center justify-between">
            <p className="font-semibold">Notifications</p>
            {unread > 0 && (
              <button type="button" className="text-xs text-text-muted hover:text-text" disabled={readAll.isPending} onClick={() => readAll.mutate()}>
                Mark all read
              </button>
            )}
          </div>
          <div className="max-h-[60vh] overflow-y-auto">
            {!data ? <Skeleton className="h-24" /> : <NotificationList items={data.items} limit={8} onNavigate={() => setOpen(false)} />}
          </div>
          <Link href={settingsHref} onClick={() => setOpen(false)} className="mt-2 block text-center text-sm font-medium text-info hover:underline">
            See all and choose how you’re notified
          </Link>
        </div>
      )}
    </div>
  );
}
