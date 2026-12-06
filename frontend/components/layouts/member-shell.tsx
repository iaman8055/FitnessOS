"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { CSSProperties, ReactNode } from "react";

import { Logo } from "@/components/layouts/logo";
import { hrefFor, SURFACES } from "@/config/navigation";
import { AccountMenu } from "@/features/auth/account-menu";
import { OfflineBanner } from "@/features/pwa/offline-banner";
import { UpdateToast } from "@/features/pwa/update-toast";
import { useAuth } from "@/lib/auth/auth-provider";
import { cn } from "@/lib/utils";

/**
 * The gym's brand colour replaces lime as the member app accent when it is light enough to carry
 * dark text and stand out on the dark background (KI-18); otherwise lime stays.
 */
function brandStyle(hex: string | null | undefined): CSSProperties | undefined {
  if (!hex || !/^#[0-9a-f]{6}$/i.test(hex)) return undefined;
  const [r = 0, g = 0, b = 0] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  const luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b;
  // --color-lime is resolved where Tailwind declares it, so both names are overridden.
  return luminance >= 0.35 ? ({ "--lime": hex, "--color-lime": hex } as CSSProperties) : undefined;
}

/** Mobile-first, dark member app shell with bottom navigation (DESIGN_SYSTEM.md §5). */
export function MemberShell({ children }: { children: ReactNode }) {
  const config = SURFACES.member;
  const pathname = usePathname();
  const { me } = useAuth();

  return (
    <div className="dark min-h-dvh bg-bg text-text" style={brandStyle(me?.gym?.brand_color)}>
      <header className="sticky top-0 z-20 flex h-[calc(3.5rem+env(safe-area-inset-top))] items-center bg-bg/95 px-4 pt-[env(safe-area-inset-top)] backdrop-blur">
        <Logo />
        <div className="ml-auto">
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
