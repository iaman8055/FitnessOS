import Link from "next/link";

import { cn } from "@/lib/utils";

export function Logo({ compact = false, tone = "dark" }: { compact?: boolean; tone?: "dark" | "light" }) {
  return (
    <Link href="/" className="flex items-center gap-2" aria-label="FitnessOS home">
      <span className="flex size-8 items-center justify-center rounded-md bg-lime font-display text-sm font-extrabold text-obsidian">
        F
      </span>
      {!compact && (
        <span
          className={cn(
            "font-display text-base font-extrabold tracking-tight",
            tone === "dark" ? "text-cloud" : "text-obsidian",
          )}
        >
          FitnessOS
        </span>
      )}
    </Link>
  );
}
