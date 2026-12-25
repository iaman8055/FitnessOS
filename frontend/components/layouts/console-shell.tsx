"use client";

import { Activity, Menu, PanelLeftClose, PanelLeftOpen, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState, type ReactNode } from "react";

import { GymBrand } from "@/components/layouts/gym-brand";
import { Logo } from "@/components/layouts/logo";
import { TopLoadingBar } from "@/components/states/quote-loader";
import { Button } from "@/components/ui/button";
import { AccountMenu } from "@/features/auth/account-menu";
import { SupportBanner } from "@/features/auth/support-banner";
import { NotificationBell } from "@/features/notifications/inbox";
import { UpdateToast } from "@/features/pwa/update-toast";
import { useAuth } from "@/lib/auth/auth-provider";
import { hrefFor, SURFACES, type Surface } from "@/config/navigation";
import { brandStyle } from "@/lib/branding";
import { cn } from "@/lib/utils";

/** Desktop-first shell for Platform Admin, Gym and Trainer surfaces (DESIGN_SYSTEM.md §5). */
export function ConsoleShell({
  surface,
  children,
}: {
  surface: Exclude<Surface, "member">;
  children: ReactNode;
}) {
  const config = SURFACES[surface];
  const pathname = usePathname();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const { me } = useAuth();
  // Gym and trainer consoles carry the gym's own brand; the platform console stays FitnessOS.
  const gym = surface !== "platform" ? me?.gym : undefined;
  const brand = (compact = false) =>
    gym ? (
      <GymBrand gym={gym} href={config.basePath} compact={compact} poweredBy />
    ) : (
      <Logo compact={compact} />
    );

  const nav = (
    <nav
      aria-label={`${config.title} navigation`}
      className="flex flex-col gap-1 p-3"
    >
      {config.items.map((item) => {
        const href = hrefFor(config, item);
        const active = item.slug
          ? pathname.startsWith(href)
          : pathname === href;
        return (
          <Link
            key={href}
            href={href}
            onClick={() => setMobileOpen(false)}
            aria-current={active ? "page" : undefined}
            title={collapsed ? item.label : undefined}
            className={cn(
              "flex h-10 items-center gap-3 rounded-md px-3 text-sm font-medium transition-colors",
              active
                ? "bg-lime text-obsidian"
                : "text-cloud/75 hover:bg-graphite hover:text-cloud",
              collapsed && "justify-center px-0",
            )}
          >
            <item.icon aria-hidden className="size-[18px] shrink-0" />
            {!collapsed && <span className="truncate">{item.label}</span>}
          </Link>
        );
      })}
    </nav>
  );

  return (
    <div className="flex min-h-dvh" style={brandStyle(gym?.brand_color)}>
      {/* Desktop sidebar */}
      <aside
        className={cn(
          "sticky top-0 hidden h-dvh shrink-0 flex-col bg-obsidian transition-[width] duration-200 lg:flex print:!hidden",
          collapsed ? "w-16" : "w-62",
        )}
      >
        <div
          className={cn(
            "flex h-14 items-center px-4",
            collapsed && "justify-center px-0",
          )}
        >
          {brand(collapsed)}
        </div>
        <div className="flex-1 overflow-y-auto">{nav}</div>
        <button
          type="button"
          onClick={() => setCollapsed((v) => !v)}
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          className="m-3 flex h-9 items-center justify-center rounded-md text-cloud/60 hover:bg-graphite hover:text-cloud"
        >
          {collapsed ? (
            <PanelLeftOpen className="size-4" />
          ) : (
            <PanelLeftClose className="size-4" />
          )}
        </button>
      </aside>

      {/* Mobile off-canvas sidebar */}
      {mobileOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <button
            type="button"
            aria-label="Close navigation"
            className="absolute inset-0 bg-obsidian/50"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="relative flex h-full w-72 flex-col bg-obsidian">
            <div className="flex h-14 items-center justify-between px-4">
              {brand()}
              <button
                type="button"
                aria-label="Close navigation"
                onClick={() => setMobileOpen(false)}
                className="text-cloud/70"
              >
                <X className="size-5" />
              </button>
            </div>
            {nav}
          </aside>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <TopLoadingBar />
        <SupportBanner />
        <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-border bg-surface px-4 print:hidden lg:px-6">
          <Button
            variant="ghost"
            size="icon"
            className="lg:hidden"
            aria-label="Open navigation"
            onClick={() => setMobileOpen(true)}
          >
            <Menu />
          </Button>
          <span className="text-sm font-semibold">{config.title}</span>
          {me?.gym && !gym && (
            <span className="hidden truncate text-sm text-text-muted sm:inline">
              · {me.gym.name}
            </span>
          )}
          <div className="ml-auto flex items-center gap-2">
            <Button variant="ghost" size="sm" asChild>
              <Link href="/status">
                <Activity aria-hidden /> System status
              </Link>
            </Button>
            {surface !== "platform" && me?.gym && (
              <NotificationBell
                settingsHref={`${config.basePath}/notifications`}
              />
            )}
            <AccountMenu />
          </div>
        </header>
        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 print:max-w-none print:p-0 lg:px-6">
          {children}
        </main>
        <UpdateToast className="bottom-4" />
      </div>
    </div>
  );
}
