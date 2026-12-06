"use client";

import { Loader2, Plus, Sparkles } from "lucide-react";
import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/controls";
import { Dialog } from "@/components/ui/dialog";

import { aiErrorText, isOpen, useAiRequest, useRequestAlternatives, type MealAlternativesRequest, type SuggestedOption } from "./api";

/** Ask for swap suggestions for one meal and add the ones the trainer likes to the draft. */
export function SwapsDialog({
  open,
  onClose,
  base,
  onAdd,
  room,
}: {
  open: boolean;
  onClose: () => void;
  base: Omit<MealAlternativesRequest, "count" | "notes">;
  onAdd: (o: SuggestedOption) => void;
  room: number;
}) {
  const request = useRequestAlternatives();
  const [count, setCount] = useState(2);
  const [added, setAdded] = useState<number[]>([]);
  const result = useAiRequest(request.data?.id ?? null);
  const r = result.data ?? request.data;
  const close = () => {
    request.reset();
    setAdded([]);
    onClose();
  };
  return (
    <Dialog open={open} onClose={close} title={`Suggest swaps for ${base.meal_name}`} description="Suggestions use foods from your library with similar calories and protein. Add the ones that fit; you can still edit them." className="max-w-xl">
      <div className="space-y-4">
        {request.error && <Alert tone="danger">{aiErrorText(request.error)}</Alert>}
        {!r ? (
          <div className="flex items-center gap-2">
            <Select aria-label="How many" className="w-32" value={count} onChange={(e) => setCount(Number(e.target.value))}>
              {[1, 2, 3].map((n) => (
                <option key={n} value={n}>
                  {n} swap{n > 1 ? "s" : ""}
                </option>
              ))}
            </Select>
            <Button disabled={request.isPending} onClick={() => request.mutate({ ...base, count, notes: null })}>
              <Sparkles aria-hidden /> Suggest
            </Button>
          </div>
        ) : isOpen(r) ? (
          <p className="flex items-center gap-2 text-sm text-text-muted">
            <Loader2 aria-hidden className="size-4 animate-spin" /> Preparing suggestions…
          </p>
        ) : r.status === "failed" ? (
          <Alert tone="danger">
            {r.error}
            {r.validation_errors?.length ? <span className="block text-xs">{r.validation_errors.slice(0, 3).join(" · ")}</span> : null}
          </Alert>
        ) : (
          <ul className="space-y-3">
            {(r.suggestions ?? []).map((o, i) => (
              <li key={i} className="flex items-start justify-between gap-3 rounded-md border border-border p-3 text-sm">
                <div className="min-w-0">
                  <p className="font-medium">{o.label}</p>
                  <p className="text-text-muted">{o.items.map((it) => `${it.food_name} ${Number(it.grams)} g`).join(" · ")}</p>
                  <p className="tabular text-xs text-text-muted">
                    {Math.round(o.kcal)} kcal · P {Math.round(o.protein_g)} g
                  </p>
                </div>
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={added.includes(i) || added.length >= room}
                  onClick={() => {
                    onAdd(o);
                    setAdded((a) => [...a, i]);
                  }}
                >
                  <Plus aria-hidden /> {added.includes(i) ? "Added" : "Add"}
                </Button>
              </li>
            ))}
          </ul>
        )}
        <div className="flex justify-end">
          <Button variant="secondary" onClick={close}>
            Done
          </Button>
        </div>
      </div>
    </Dialog>
  );
}
