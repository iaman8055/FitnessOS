"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

import { GymBrand } from "@/components/layouts/gym-brand";
import { Logo } from "@/components/layouts/logo";
import { hrefFor, SURFACES } from "@/config/navigation";
import { AccountMenu } from "@/features/auth/account-menu";
import { OfflineBanner } from "@/features/pwa/offline-banner";
import { UpdateToast } from "@/features/pwa/update-toast";
import { useAuth } from "@/lib/auth/auth-provider";
import { brandStyle } from "@/lib/branding";
import { cn } from "@/lib/utils";

/** Mobile-first, dark member app shell with bottom navigation (DESIGN_SYSTEM.md §5). */
export function MemberShell({ children }: { children: ReactNode }) {
  const config = SURFACES.member;
  const pathname = usePathname();
  const { me } = useAuth();

  return (
    <div
      className="dark min-h-dvh bg-bg text-text"
      style={brandStyle(me?.gym?.brand_color)}
    >
      <header className="sticky top-0 z-20 flex h-[calc(3.5rem+env(safe-area-inset-top))] items-center bg-bg/95 px-4 pt-[env(safe-area-inset-top)] backdrop-blur">
        {me?.gym ? (
          <GymBrand gym={me.gym} href={config.basePath} poweredBy />
        ) : (
          <Logo />
        )}
        <div className="ml-auto pl-3">
          <AccountMenu tone="dark" />
        </div>
      </header>
      <main className="mx-auto w-full max-w-md px-4 pb-28 pt-2">
        <OfflineBanner />
        {children}
      </main>
      <UpdateToast className="bottom-[calc(5rem+env(safe-area-inset-bottom))]" />
      <nav
        aria-label="Member navigation"
        className="fixed inset-x-0 bottom-0 z-20 border-t border-border bg-graphite/90 pb-[env(safe-area-inset-bottom)] backdrop-blur-lg"
      >
        <ul className="mx-auto grid h-16 max-w-md grid-cols-5">
          {config.items.map((item) => {
            const href = hrefFor(config, item);
            const active = item.slug
              ? pathname.startsWith(href)
              : pathname === href;
            return (
              <li key={href}>
                <Link
                  href={href}
                  aria-current={active ? "page" : undefined}
                  className={cn(
                    "flex h-full flex-col items-center justify-center gap-1 text-[11px] font-medium transition-colors",
                    active ? "text-lime" : "text-text-muted hover:text-text",
                  )}
                >
                  <span
                    className={cn(
                      "flex h-7 w-12 items-center justify-center rounded-full transition-all duration-200",
                      active ? "bg-lime text-obsidian" : "bg-transparent",
                    )}
                  >
                    <item.icon aria-hidden className="size-5" />
                  </span>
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
