import Link from "next/link";

import { cn } from "@/lib/utils";

const TABS = [
  { key: "workout", label: "Workout", href: "/m/train" },
  { key: "meals", label: "Meals", href: "/m/train/meals" },
] as const;

export function TrainTabs({ active }: { active: (typeof TABS)[number]["key"] }) {
  return (
    <nav aria-label="Train" className="flex rounded-md border border-border p-0.5 text-sm font-medium">
      {TABS.map((t) => (
        <Link
          key={t.key}
          href={t.href}
          aria-current={active === t.key ? "page" : undefined}
          className={cn("flex-1 rounded px-3 py-1.5 text-center", active === t.key ? "bg-obsidian text-cloud" : "text-text-muted")}
        >
          {t.label}
        </Link>
      ))}
    </nav>
  );
}
