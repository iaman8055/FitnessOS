"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

import { Logo } from "@/components/layouts/logo";
import { hrefFor, SURFACES } from "@/config/navigation";
import { cn } from "@/lib/utils";

/** Mobile-first, dark member app shell with bottom navigation (DESIGN_SYSTEM.md §5). */
export function MemberShell({ children }: { children: ReactNode }) {
  const config = SURFACES.member;
  const pathname = usePathname();

  return (
    <div className="dark min-h-dvh bg-bg text-text">
      <header className="sticky top-0 z-20 flex h-14 items-center bg-bg/95 px-4 pt-[env(safe-area-inset-top)] backdrop-blur">
        <Logo />
      </header>
      <main className="mx-auto w-full max-w-md px-4 pb-28 pt-2">{children}</main>
      <nav
        aria-label="Member navigation"
        className="fixed inset-x-0 bottom-0 z-20 border-t border-border bg-graphite pb-[env(safe-area-inset-bottom)]"
      >
        <ul className="mx-auto grid h-16 max-w-md grid-cols-5">
          {config.items.map((item) => {
            const href = hrefFor(config, item);
            const active = item.slug ? pathname.startsWith(href) : pathname === href;
            return (
              <li key={href}>
                <Link
                  href={href}
                  aria-current={active ? "page" : undefined}
                  className={cn(
                    "flex h-full flex-col items-center justify-center gap-1 text-[11px] font-medium",
                    active ? "text-lime" : "text-text-muted hover:text-text",
                  )}
                >
                  <item.icon aria-hidden className="size-5" />
                  {item.label}
                </Link>
              </li>
            );
          })}
        </ul>
      </nav>
    </div>
  );
}
