import type { Metadata } from "next";
import Link from "next/link";

import { Logo } from "@/components/layouts/logo";
import { ReadinessPanel } from "@/features/system/readiness-panel";

export const metadata: Metadata = { title: "System status" };

export default function StatusPage() {
  return (
    <div className="mx-auto flex min-h-dvh max-w-2xl flex-col gap-6 px-4 py-10">
      <div className="flex items-center justify-between">
        <div className="rounded-md bg-obsidian px-3 py-2">
          <Logo />
        </div>
        <Link href="/" className="text-sm font-medium text-accent-text hover:underline">
          Back to FitnessOS
        </Link>
      </div>
      <h1 className="text-2xl font-bold">System status</h1>
      <ReadinessPanel />
    </div>
  );
}
