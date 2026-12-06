"use client";

import { ArrowLeft, Plus, Search } from "lucide-react";
import Link from "next/link";
import { useDeferredValue, useState } from "react";

import { PageHeader, Table, Td, Th } from "@/components/data/data";
import { FormField } from "@/components/forms/form-field";
import { ErrorState } from "@/components/states/error-state";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/controls";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useAuth } from "@/lib/auth/auth-provider";
import { humanize } from "@/lib/format";

import { errorText, useFoods, useSaveFood, type Food } from "./api";

const DIET_TAGS = ["veg", "vegan", "egg", "non_veg", "jain"] as const;
type DietTag = (typeof DIET_TAGS)[number];

export function FoodsView({ basePath }: { basePath: string }) {
  const { me } = useAuth();
  const canEdit = me?.permissions.includes("nutrition.manage") ?? false;
  const [search, setSearch] = useState("");
  const [diet, setDiet] = useState<DietTag | "">("");
  const [source, setSource] = useState<"" | "global" | "custom">("");
  const q = useDeferredValue(search.trim());
  const { data, error, isPending, refetch } = useFoods({ q: q || undefined, diet: diet || undefined, source: source || undefined, includeArchived: source === "custom" });
  const [editing, setEditing] = useState<Food | "new" | null>(null);

  return (
    <div className="space-y-5">
      <Link href={basePath} className="inline-flex items-center gap-1 text-sm font-medium text-accent-text hover:underline">
        <ArrowLeft aria-hidden className="size-4" /> Nutrition plans
      </Link>
      <PageHeader
        title="Food library"
        description="Values are per 100 g and approximate. Library foods are shared by every gym; custom foods are yours."
        actions={
          canEdit && (
            <Button onClick={() => setEditing("new")}>
              <Plus aria-hidden /> Custom food
            </Button>
          )
        }
      />
      <div className="flex flex-col gap-3 sm:flex-row">
        <div className="relative flex-1">
          <Search aria-hidden className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-text-muted" />
          <Input type="search" aria-label="Search foods" className="pl-9" placeholder="Search foods" value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
        <Select aria-label="Diet" className="sm:w-40" value={diet} onChange={(e) => setDiet(e.target.value as DietTag | "")}>
          <option value="">Any diet</option>
          {DIET_TAGS.map((d) => (
            <option key={d} value={d}>
              {humanize(d)}
            </option>
          ))}
        </Select>
        <Select aria-label="Source" className="sm:w-40" value={source} onChange={(e) => setSource(e.target.value as typeof source)}>
          <option value="">All foods</option>
          <option value="global">Library</option>
          <option value="custom">Custom</option>
        </Select>
      </div>
      {isPending ? (
        <Skeleton className="h-96" />
      ) : error ? (
        <ErrorState error={error} title="Couldn't load foods" onRetry={() => void refetch()} />
      ) : (
        <div className="overflow-x-auto rounded-md border border-border">
          <Table>
            <thead>
              <tr>
                <Th>Food</Th>
                <Th>Serving</Th>
                <Th className="text-right">kcal</Th>
                <Th className="text-right">Protein</Th>
                <Th className="text-right">Carbs</Th>
                <Th className="text-right">Fat</Th>
                <Th className="text-right">Fiber</Th>
                {canEdit && <Th />}
              </tr>
            </thead>
            <tbody>
              {data.map((f) => (
                <tr key={f.id}>
                  <Td>
                    <span className="font-medium">{f.name}</span>{" "}
                    {f.source === "custom" && <Badge tone="neutral">Custom</Badge>} {f.status === "archived" && <Badge tone="neutral">Archived</Badge>}
                    <span className="block text-xs text-text-muted">
                      {humanize(f.category)}
                      {f.diet_tags.length > 0 && ` · ${f.diet_tags.map(humanize).join(", ")}`}
                    </span>
                  </Td>
                  <Td className="text-sm text-text-muted">
                    {f.serving_name} ({Number(f.serving_grams)} g)
                  </Td>
                  <Td className="tabular text-right">{Number(f.kcal)}</Td>
                  <Td className="tabular text-right">{Number(f.protein_g)} g</Td>
                  <Td className="tabular text-right">{Number(f.carbs_g)} g</Td>
                  <Td className="tabular text-right">{Number(f.fat_g)} g</Td>
                  <Td className="tabular text-right">{Number(f.fiber_g)} g</Td>
                  {canEdit && (
                    <Td className="text-right">
                      {f.source === "custom" && (
                        <Button size="sm" variant="ghost" onClick={() => setEditing(f)}>
                          Edit
                        </Button>
                      )}
                    </Td>
                  )}
                </tr>
              ))}
              {data.length === 0 && (
                <tr>
                  <Td colSpan={8} className="text-sm text-text-muted">
                    No foods match.
                  </Td>
                </tr>
              )}
            </tbody>
          </Table>
        </div>
      )}
      <FoodDialog key={editing === "new" ? "new" : (editing?.id ?? "none")} food={editing} onClose={() => setEditing(null)} />
    </div>
  );
}

function FoodDialog({ food, onClose }: { food: Food | "new" | null; onClose: () => void }) {
  const save = useSaveFood();
  const existing = food && food !== "new" ? food : null;
  const [tags, setTags] = useState<DietTag[]>((existing?.diet_tags ?? []) as DietTag[]);
  const close = () => {
    save.reset();
    onClose();
  };
  return (
    <Dialog open={food !== null} onClose={close} title={existing ? `Edit ${existing.name}` : "Custom food"} description="Enter nutrition per 100 g (from the label or a trusted source).">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          const n = (k: string) => String(f.get(k) ?? "0") || "0";
          const body = {
            name: String(f.get("name")).trim(),
            category: String(f.get("category")).trim().toLowerCase(),
            diet_tags: tags,
            serving_name: String(f.get("serving_name")).trim(),
            serving_grams: n("serving_grams"),
            kcal: n("kcal"),
            protein_g: n("protein_g"),
            carbs_g: n("carbs_g"),
            fat_g: n("fat_g"),
            fiber_g: n("fiber_g"),
          };
          save.mutate({ id: existing?.id, body }, { onSuccess: close });
        }}
      >
        {save.error && <Alert tone="danger">{errorText(save.error)}</Alert>}
        <div className="grid gap-4 sm:grid-cols-2">
          <FormField label="Name" name="name" required minLength={2} defaultValue={existing?.name} />
          <FormField label="Category" name="category" required minLength={2} placeholder="grain, dairy, snack…" defaultValue={existing?.category} />
          <FormField label="Serving name" name="serving_name" required placeholder="1 bowl" defaultValue={existing?.serving_name} />
          <FormField label="Serving size (g)" name="serving_grams" type="number" step="0.1" min={0.1} required defaultValue={existing ? Number(existing.serving_grams) : 100} />
        </div>
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-5">
          <FormField label="kcal" name="kcal" type="number" step="0.1" min={0} max={900} required defaultValue={existing ? Number(existing.kcal) : undefined} />
          <FormField label="Protein g" name="protein_g" type="number" step="0.1" min={0} max={100} required defaultValue={existing ? Number(existing.protein_g) : undefined} />
          <FormField label="Carbs g" name="carbs_g" type="number" step="0.1" min={0} max={100} required defaultValue={existing ? Number(existing.carbs_g) : undefined} />
          <FormField label="Fat g" name="fat_g" type="number" step="0.1" min={0} max={100} required defaultValue={existing ? Number(existing.fat_g) : undefined} />
          <FormField label="Fiber g" name="fiber_g" type="number" step="0.1" min={0} max={100} defaultValue={existing ? Number(existing.fiber_g) : 0} />
        </div>
        <fieldset className="space-y-2">
          <legend className="text-sm font-medium">Suitable for</legend>
          <div className="flex flex-wrap gap-3">
            {DIET_TAGS.map((t) => (
              <label key={t} className="flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  className="size-4 accent-lime-strong"
                  checked={tags.includes(t)}
                  onChange={() => setTags((cur) => (cur.includes(t) ? cur.filter((x) => x !== t) : [...cur, t]))}
                />
                {humanize(t)}
              </label>
            ))}
          </div>
        </fieldset>
        <div className="flex justify-between gap-2">
          <div>
            {existing && (
              <Button
                type="button"
                variant="ghost"
                disabled={save.isPending}
                onClick={() => save.mutate({ id: existing.id, body: { status: existing.status === "active" ? "archived" : "active" } }, { onSuccess: close })}
              >
                {existing.status === "active" ? "Archive" : "Restore"}
              </Button>
            )}
          </div>
          <div className="flex gap-2">
            <Button type="button" variant="secondary" onClick={close}>
              Cancel
            </Button>
            <Button type="submit" disabled={save.isPending}>
              Save food
            </Button>
          </div>
        </div>
      </form>
    </Dialog>
  );
}
