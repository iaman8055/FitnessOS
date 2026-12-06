"use client";

import { ArrowLeft, Pencil, Plus, Search } from "lucide-react";
import Link from "next/link";
import { useDeferredValue, useState, type FormEvent } from "react";

import { PageHeader, Table, Td, Th } from "@/components/data/data";
import { FormField } from "@/components/forms/form-field";
import { ErrorState } from "@/components/states/error-state";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field, Select, Textarea } from "@/components/ui/controls";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError } from "@/lib/api/errors";
import { useAuth } from "@/lib/auth/auth-provider";
import { humanize } from "@/lib/format";

import { useExercises, useSaveExercise, type Category, type Exercise } from "./api";
import { CATEGORIES } from "./exercise-picker";

const split = (v: FormDataEntryValue | null) => String(v ?? "").split(",").map((x) => x.trim()).filter(Boolean);

export function ExerciseLibrary({ basePath }: { basePath: string }) {
  const { me } = useAuth();
  const canEdit = me?.permissions.includes("workouts.manage") ?? false;
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState<Category | "">("");
  const [source, setSource] = useState<"" | "global" | "custom">("");
  const q = useDeferredValue(search.trim());
  const { data, error, isPending, refetch } = useExercises({ q: q || undefined, category: category || undefined, source: source || undefined, includeArchived: source === "custom" });
  const [editing, setEditing] = useState<Exercise | "new" | null>(null);

  return (
    <div className="space-y-5">
      <Link href={basePath} className="inline-flex items-center gap-1 text-sm font-medium text-accent-text hover:underline">
        <ArrowLeft aria-hidden className="size-4" /> Workout plans
      </Link>
      <PageHeader
        title="Exercise library"
        description="The FitnessOS library plus your gym's own exercises."
        actions={
          canEdit && (
            <Button onClick={() => setEditing("new")}>
              <Plus aria-hidden /> Custom exercise
            </Button>
          )
        }
      />
      <div className="flex flex-col gap-3 sm:flex-row">
        <div className="relative flex-1">
          <Search aria-hidden className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-text-muted" />
          <Input type="search" aria-label="Search exercises" className="pl-9" placeholder="Search" value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
        <Select aria-label="Category" className="sm:w-40" value={category} onChange={(e) => setCategory(e.target.value as Category | "")}>
          <option value="">All types</option>
          {CATEGORIES.map((c) => (
            <option key={c} value={c}>
              {humanize(c)}
            </option>
          ))}
        </Select>
        <Select aria-label="Source" className="sm:w-40" value={source} onChange={(e) => setSource(e.target.value as typeof source)}>
          <option value="">All exercises</option>
          <option value="global">FitnessOS library</option>
          <option value="custom">Your custom ones</option>
        </Select>
      </div>
      {isPending ? (
        <Skeleton className="h-96" />
      ) : error ? (
        <ErrorState error={error} title="Couldn't load exercises" onRetry={() => void refetch()} />
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Exercise</Th>
              <Th>Type</Th>
              <Th>Muscles</Th>
              <Th>Equipment</Th>
              <Th>Level</Th>
              {canEdit && <Th className="sr-only">Edit</Th>}
            </tr>
          </thead>
          <tbody>
            {data.map((e) => (
              <tr key={e.id} className={e.status === "archived" ? "text-text-muted" : ""}>
                <Td className="font-medium">
                  {e.name} {e.source === "custom" && <Badge tone="neutral">Custom</Badge>} {e.status === "archived" && <Badge tone="neutral">Archived</Badge>}
                </Td>
                <Td>{humanize(e.category)}</Td>
                <Td>
                  {humanize(e.primary_muscle)}
                  {e.secondary_muscles.length > 0 && <span className="text-text-muted"> · {e.secondary_muscles.join(", ")}</span>}
                </Td>
                <Td className="text-text-muted">{e.equipment.join(", ") || "—"}</Td>
                <Td className="capitalize">{e.difficulty}</Td>
                {canEdit && (
                  <Td className="text-right">
                    {e.source === "custom" && (
                      <Button size="icon" variant="ghost" aria-label={`Edit ${e.name}`} onClick={() => setEditing(e)}>
                        <Pencil />
                      </Button>
                    )}
                  </Td>
                )}
              </tr>
            ))}
          </tbody>
        </Table>
      )}
      <ExerciseDialog exercise={editing} onClose={() => setEditing(null)} />
    </div>
  );
}

function ExerciseDialog({ exercise, onClose }: { exercise: Exercise | "new" | null; onClose: () => void }) {
  const save = useSaveExercise();
  const e = exercise && exercise !== "new" ? exercise : null;
  const submit = (ev: FormEvent<HTMLFormElement>) => {
    ev.preventDefault();
    const f = new FormData(ev.currentTarget);
    const body = {
      name: String(f.get("name")).trim(),
      category: f.get("category") as Category,
      primary_muscle: String(f.get("primary_muscle")).trim(),
      secondary_muscles: split(f.get("secondary")),
      equipment: split(f.get("equipment")),
      difficulty: f.get("difficulty") as Exercise["difficulty"],
      is_unilateral: f.get("unilateral") === "on",
      instructions: String(f.get("instructions") ?? "").split("\n").map((x) => x.trim()).filter(Boolean),
      video_url: String(f.get("video_url") ?? "").trim() || null,
      ...(e ? { status: f.get("status") as Exercise["status"] } : {}),
    };
    save.mutate({ id: e?.id, body }, { onSuccess: () => { save.reset(); onClose(); } });
  };
  return (
    <Dialog open={exercise !== null} onClose={() => { save.reset(); onClose(); }} title={e ? `Edit ${e.name}` : "Custom exercise"} className="max-w-2xl">
      {exercise !== null && (
        <form key={e?.id ?? "new"} className="space-y-4" onSubmit={submit}>
          {save.error && <Alert tone="danger">{save.error instanceof ApiError ? save.error.detail : "Couldn't save."}</Alert>}
          <div className="grid gap-4 sm:grid-cols-2">
            <FormField label="Name" name="name" required defaultValue={e?.name} />
            <Field label="Type">
              {(id) => (
                <Select id={id} name="category" defaultValue={e?.category ?? "strength"}>
                  {CATEGORIES.map((c) => (
                    <option key={c} value={c}>
                      {humanize(c)}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <FormField label="Primary muscle" name="primary_muscle" required defaultValue={e?.primary_muscle} />
            <FormField label="Secondary muscles" name="secondary" hint="Comma separated" defaultValue={e?.secondary_muscles.join(", ")} />
            <FormField label="Equipment" name="equipment" hint="Comma separated" defaultValue={e?.equipment.join(", ")} />
            <Field label="Level">
              {(id) => (
                <Select id={id} name="difficulty" defaultValue={e?.difficulty ?? "beginner"}>
                  <option value="beginner">Beginner</option>
                  <option value="intermediate">Intermediate</option>
                  <option value="advanced">Advanced</option>
                </Select>
              )}
            </Field>
            <FormField label="Video link" name="video_url" type="url" placeholder="https://" defaultValue={e?.video_url ?? ""} />
            {e && (
              <Field label="Status">
                {(id) => (
                  <Select id={id} name="status" defaultValue={e.status}>
                    <option value="active">Active</option>
                    <option value="archived">Archived</option>
                  </Select>
                )}
              </Field>
            )}
          </div>
          <Field label="Coaching cues" hint="One step per line">
            {(id, d) => <Textarea id={id} aria-describedby={d} name="instructions" defaultValue={e?.instructions.join("\n")} />}
          </Field>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" name="unilateral" defaultChecked={e?.is_unilateral} className="size-4 accent-lime-strong" />
            One side at a time (unilateral)
          </label>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" disabled={save.isPending}>
              {save.isPending ? "Saving…" : "Save exercise"}
            </Button>
          </div>
        </form>
      )}
    </Dialog>
  );
}
