"use client";

import { Search } from "lucide-react";
import { useDeferredValue, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/controls";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { humanize } from "@/lib/format";

import { useExercises, type Category, type Exercise } from "./api";

export const CATEGORIES: Category[] = ["strength", "core", "cardio", "plyometric", "mobility"];

/** Search the library (global + custom) and pick one exercise. */
export function ExercisePicker({
  open,
  onClose,
  onPick,
  title = "Add exercise",
  exclude = [],
}: {
  open: boolean;
  onClose: () => void;
  onPick: (e: Exercise) => void;
  title?: string;
  exclude?: string[];
}) {
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState<Category | "">("");
  const q = useDeferredValue(search.trim());
  const { data, isPending } = useExercises({ q: q || undefined, category: category || undefined }, open);
  const skip = new Set(exclude);
  return (
    <Dialog open={open} onClose={onClose} title={title} className="max-w-2xl">
      <div className="space-y-3">
        <div className="flex gap-2">
          <div className="relative flex-1">
            <Search aria-hidden className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-text-muted" />
            <Input autoFocus type="search" aria-label="Search exercises" placeholder="Squat, row, plank…" className="pl-9" value={search} onChange={(e) => setSearch(e.target.value)} />
          </div>
          <Select aria-label="Category" className="w-36" value={category} onChange={(e) => setCategory(e.target.value as Category | "")}>
            <option value="">All types</option>
            {CATEGORIES.map((c) => (
              <option key={c} value={c}>
                {humanize(c)}
              </option>
            ))}
          </Select>
        </div>
        {isPending ? (
          <Skeleton className="h-64" />
        ) : (
          <ul className="max-h-96 divide-y divide-border overflow-y-auto">
            {data?.filter((e) => !skip.has(e.id)).map((e) => (
              <li key={e.id} className="flex items-center justify-between gap-3 py-2">
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium">
                    {e.name} {e.source === "custom" && <Badge tone="neutral">Custom</Badge>}
                  </p>
                  <p className="truncate text-xs text-text-muted">
                    {humanize(e.primary_muscle)} · {e.equipment.join(", ") || "no equipment"}
                  </p>
                </div>
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => {
                    onPick(e);
                    onClose();
                  }}
                >
                  Add
                </Button>
              </li>
            ))}
            {data?.length === 0 && <li className="py-4 text-sm text-text-muted">No exercises match. Add a custom one from the exercise library.</li>}
          </ul>
        )}
      </div>
    </Dialog>
  );
}
