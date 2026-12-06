"use client";

import { Search } from "lucide-react";
import { useDeferredValue, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { humanize } from "@/lib/format";

import { round, useFoods, useMyFoods, type Food } from "./api";

/** Search the food library (global + this gym's custom foods) and pick one. */
export function FoodPicker({
  open,
  onClose,
  onPick,
  title = "Add food",
  self = false,
}: {
  open: boolean;
  onClose: () => void;
  onPick: (f: Food) => void;
  title?: string;
  /** Member app: search through /me/foods. */
  self?: boolean;
}) {
  const [search, setSearch] = useState("");
  const q = useDeferredValue(search.trim());
  const staff = useFoods({ q: q || undefined }, open && !self);
  const mine = useMyFoods(q || undefined, open && self);
  const { data, isPending } = self ? mine : staff;
  return (
    <Dialog open={open} onClose={onClose} title={title} className="max-w-2xl">
      <div className="space-y-3">
        <div className="relative">
          <Search aria-hidden className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-text-muted" />
          <Input autoFocus type="search" aria-label="Search foods" placeholder="Roti, paneer, banana…" className="pl-9" value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
        {isPending ? (
          <Skeleton className="h-64" />
        ) : (
          <ul className="max-h-96 divide-y divide-border overflow-y-auto">
            {data?.map((f) => (
              <li key={f.id} className="flex items-center justify-between gap-3 py-2">
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium">
                    {f.name} {f.source === "custom" && <Badge tone="neutral">Custom</Badge>}
                  </p>
                  <p className="truncate text-xs text-text-muted">
                    {humanize(f.category)} · per 100 g: {round(Number(f.kcal))} kcal, P {Number(f.protein_g)} g · serving {f.serving_name} ({Number(f.serving_grams)} g)
                  </p>
                </div>
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => {
                    onPick(f);
                    onClose();
                  }}
                >
                  Add
                </Button>
              </li>
            ))}
            {data?.length === 0 && <li className="py-4 text-sm text-text-muted">No foods match. Add a custom food from the food library.</li>}
          </ul>
        )}
      </div>
    </Dialog>
  );
}
