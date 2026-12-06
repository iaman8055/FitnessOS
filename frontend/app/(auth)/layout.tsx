import type { ReactNode } from "react";

import { Logo } from "@/components/layouts/logo";

/** Dark, single-card layout for sign-in and account recovery screens (mobile-first). */
export default function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <div className="dark flex min-h-dvh flex-col bg-bg text-text">
      <header className="px-4 pt-[max(env(safe-area-inset-top),1.25rem)] sm:px-8">
        <Logo />
      </header>
      <main className="flex flex-1 items-start justify-center px-4 py-10 sm:items-center sm:py-16">
        <div className="w-full max-w-sm">{children}</div>
      </main>
      <footer className="px-4 pb-6 text-center text-xs text-text-muted">FitnessOS · Gym management and coaching</footer>
    </div>
  );
}
