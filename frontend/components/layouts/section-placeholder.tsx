import { Construction } from "lucide-react";

import { EmptyState } from "@/components/states/empty-state";
import { Badge } from "@/components/ui/badge";
import type { NavItem } from "@/config/navigation";

/**
 * Shown for a section whose roadmap phase hasn't been built yet. Deliberately shows no sample
 * data: the application never presents mock numbers as real (master prompt §23–24).
 */
export function SectionPlaceholder({ item }: { item: NavItem }) {
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-bold leading-8">{item.label}</h1>
        <Badge tone="neutral">Phase {item.phase}</Badge>
      </div>
      <EmptyState
        icon={Construction}
        title="Not built yet"
        description={`${item.description} This section is delivered in Phase ${item.phase} of the roadmap.`}
      />
    </div>
  );
}
