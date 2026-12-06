"use client";

import { Calculator, Pencil, Plus, Ruler, Trash2 } from "lucide-react";
import { useState } from "react";

import { DefinitionList } from "@/components/data/data";
import { FormField } from "@/components/forms/form-field";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, Select } from "@/components/ui/controls";
import { Dialog } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDate, humanize } from "@/lib/format";

import {
  ACTIVITY_LABEL,
  DIET_LABEL,
  errorText,
  GOAL_LABEL,
  MEDICAL_FLAGS,
  num,
  useAddMetric,
  useCalculateTargets,
  useDeleteMetric,
  useProgress,
  useSaveProfile,
  useSaveTargets,
  type CalcResult,
  type Diet,
  type FitnessProfileIn,
  type Progress,
} from "./api";
import { WeightChart } from "./weight-chart";

type Mode = { memberId?: string; canRecord: boolean; canSetTargets: boolean; canCalculate: boolean };

const BMI_TONE: Record<string, "success" | "warning" | "danger" | "info"> = {
  underweight: "info",
  normal: "success",
  overweight: "warning",
  obese: "danger",
};

/** Profile, BMI, body measurements and nutrition targets for one member (staff) or yourself (member). */
export function ProgressPanel({ memberId, canRecord, canSetTargets, canCalculate, compact = false }: Mode & { compact?: boolean }) {
  const { data, error, isPending } = useProgress(memberId);
  const [dialog, setDialog] = useState<null | "profile" | "metric" | "targets">(null);
  const del = useDeleteMetric(memberId);
  const mode: Mode = { memberId, canRecord, canSetTargets, canCalculate };

  if (isPending) return <Skeleton className="h-64" />;
  if (error) return <Alert tone="danger">{errorText(error)}</Alert>;

  const weights = data.metrics.filter((m) => m.weight_kg !== null).map((m) => ({ date: m.measured_on, value: Number(m.weight_kg) }));
  const p = data.profile;

  return (
    <div className="space-y-4">
      <div className={compact ? "space-y-4" : "grid gap-4 lg:grid-cols-2"}>
        <Card>
          <CardHeader className="flex-row items-start justify-between gap-2">
            <div>
              <CardTitle className="text-base">Body & goal</CardTitle>
              <CardDescription>BMI is an estimate and doesn&apos;t account for muscle mass.</CardDescription>
            </div>
            {canRecord && (
              <Button size="sm" variant="ghost" onClick={() => setDialog("profile")}>
                <Pencil aria-hidden /> Edit
              </Button>
            )}
          </CardHeader>
          <CardContent className="space-y-3">
            {data.bmi ? (
              <div className="flex flex-wrap items-baseline gap-3">
                <span className="tabular font-display text-3xl font-extrabold">{data.bmi.value.toFixed(1)}</span>
                <span className="text-sm text-text-muted">BMI</span>
                <Badge tone={BMI_TONE[data.bmi.category] ?? "neutral"}>{humanize(data.bmi.category)}</Badge>
                {data.bmi.asian_category && <span className="text-xs text-text-muted">Asian cut-offs: {humanize(data.bmi.asian_category)}</span>}
              </div>
            ) : (
              <p className="text-sm text-text-muted">Add height and a weigh-in to see BMI.</p>
            )}
            {p ? (
              <DefinitionList
                items={[
                  ["Height", p.height_cm ? `${Number(p.height_cm)} cm` : "—"],
                  ["Age", p.age ?? "Add date of birth"],
                  ["Goal", GOAL_LABEL[p.goal]],
                  ["Activity", ACTIVITY_LABEL[p.activity_level].split(" (")[0]],
                  ["Diet", p.dietary_preference ? DIET_LABEL[p.dietary_preference] : "—"],
                  ["Allergies", p.allergies.join(", ") || "—"],
                  ...(p.medical_flags.length ? ([["Health notes", p.medical_flags.map(humanize).join(", ")]] as [string, string][]) : []),
                ]}
              />
            ) : (
              <p className="text-sm text-text-muted">No fitness profile yet.</p>
            )}
          </CardContent>
        </Card>

        <TargetsCard data={data} mode={mode} onSet={() => setDialog("targets")} />
      </div>

      <Card>
        <CardHeader className="flex-row items-start justify-between gap-2">
          <div>
            <CardTitle className="text-base">Weight</CardTitle>
            <CardDescription>{weights.length ? `${weights.length} weigh-in(s)` : "No weigh-ins yet"}</CardDescription>
          </div>
          {canRecord && (
            <Button size="sm" variant="secondary" onClick={() => setDialog("metric")}>
              <Plus aria-hidden /> Measurement
            </Button>
          )}
        </CardHeader>
        <CardContent className="space-y-4">
          <WeightChart points={weights} />
          {data.metrics.length > 0 && (
            <details className="text-sm">
              <summary className="cursor-pointer text-text-muted">All measurements ({data.metrics.length})</summary>
              <ul className="mt-2 divide-y divide-border">
                {data.metrics.map((m) => (
                  <li key={m.id} className="flex items-center justify-between gap-2 py-2">
                    <span>
                      <span className="font-medium">{formatDate(m.measured_on)}</span>{" "}
                      <span className="text-text-muted">
                        {[
                          m.weight_kg && `${Number(m.weight_kg)} kg`,
                          m.body_fat_pct && `${Number(m.body_fat_pct)}% fat`,
                          m.waist_cm && `waist ${Number(m.waist_cm)}`,
                          m.hip_cm && `hip ${Number(m.hip_cm)}`,
                          m.chest_cm && `chest ${Number(m.chest_cm)}`,
                          m.arm_cm && `arm ${Number(m.arm_cm)}`,
                          m.thigh_cm && `thigh ${Number(m.thigh_cm)}`,
                        ]
                          .filter(Boolean)
                          .join(" · ")}
                        {m.source === "staff" && " · by staff"}
                      </span>
                    </span>
                    {canRecord && (
                      <Button size="icon" variant="ghost" aria-label="Delete measurement" disabled={del.isPending} onClick={() => del.mutate(m.id)}>
                        <Trash2 />
                      </Button>
                    )}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </CardContent>
      </Card>

      <ProfileDialog open={dialog === "profile"} onClose={() => setDialog(null)} memberId={memberId} progress={data} />
      <MetricDialog open={dialog === "metric"} onClose={() => setDialog(null)} memberId={memberId} />
      {memberId && <TargetsDialog open={dialog === "targets"} onClose={() => setDialog(null)} memberId={memberId} />}
    </div>
  );
}

function TargetsCard({ data, mode, onSet }: { data: Progress; mode: Mode; onSet: () => void }) {
  const estimate = useCalculateTargets(mode.memberId);
  const t = data.targets;
  return (
    <Card>
      <CardHeader className="flex-row items-start justify-between gap-2">
        <div>
          <CardTitle className="text-base">Daily targets</CardTitle>
          <CardDescription>{t ? (t.source === "calculated" ? `Calculated · ${formatDate(t.updated_at)}` : `Set by your coach · ${formatDate(t.updated_at)}`) : "Not set yet"}</CardDescription>
        </div>
        {mode.canSetTargets && mode.memberId && (
          <Button size="sm" variant="ghost" onClick={onSet}>
            <Calculator aria-hidden /> Set
          </Button>
        )}
      </CardHeader>
      <CardContent className="space-y-3">
        {t ? (
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <Stat label="Calories" value={`${t.kcal}`} unit="kcal" />
            <Stat label="Protein" value={`${t.protein_g}`} unit="g" />
            <Stat label="Carbs" value={`${t.carbs_g}`} unit="g" />
            <Stat label="Fat" value={`${t.fat_g}`} unit="g" />
          </div>
        ) : (
          <p className="text-sm text-text-muted">{mode.memberId ? "Calculate targets from the profile, or set them manually." : "Your coach will set your targets. You can see an estimate below."}</p>
        )}
        {t?.note && <p className="text-sm text-text-muted">{t.note}</p>}
        {!mode.memberId && mode.canCalculate && (
          <div className="space-y-2">
            <Button size="sm" variant="secondary" disabled={estimate.isPending} onClick={() => estimate.mutate({ deficit_pct: 15, surplus_pct: 10, protein_g_per_kg: 1.6, use_body_fat: true })}>
              <Calculator aria-hidden /> Estimate my needs
            </Button>
            {estimate.error && <Alert tone="danger">{errorText(estimate.error)}</Alert>}
            {estimate.data && <CalcSummary r={estimate.data} />}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function Stat({ label, value, unit }: { label: string; value: string; unit: string }) {
  return (
    <div>
      <p className="text-xs text-text-muted">{label}</p>
      <p className="tabular text-lg font-semibold">
        {value} <span className="text-xs font-normal text-text-muted">{unit}</span>
      </p>
    </div>
  );
}

export function CalcSummary({ r }: { r: CalcResult }) {
  if (r.missing?.length) return <Alert tone="info">Add {r.missing.join(", ")} first.</Alert>;
  if (r.blocked)
    return (
      <Alert tone="danger">
        {r.blocked_reasons.join(" ")} Targets need to be set by a coach or health professional.
      </Alert>
    );
  return (
    <div className="space-y-1 rounded-md border border-border p-3 text-sm">
      <p className="tabular font-semibold">
        {r.kcal} kcal · P {r.protein_g} g · C {r.carbs_g} g · F {r.fat_g} g{r.fiber_g ? ` · fiber ${r.fiber_g} g` : ""}
      </p>
      <p className="text-xs text-text-muted">
        Estimate ({r.method}): BMR {Math.round(r.bmr ?? 0)} kcal, maintenance {Math.round(r.tdee ?? 0)} kcal{r.floor_applied ? " · minimum calorie floor applied" : ""}.
      </p>
      {r.notes.map((n) => (
        <p key={n} className="text-xs text-text-muted">
          {n}
        </p>
      ))}
    </div>
  );
}

function ProfileDialog({ open, onClose, memberId, progress }: { open: boolean; onClose: () => void; memberId?: string; progress: Progress }) {
  const save = useSaveProfile(memberId);
  const p = progress.profile;
  const [flags, setFlags] = useState<string[]>(p?.medical_flags ?? []);
  const hadConsent = Boolean(p?.health_data_consent_at);
  const close = () => {
    save.reset();
    onClose();
  };
  const list = (v: FormDataEntryValue | null) =>
    String(v ?? "")
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
  return (
    <Dialog open={open} onClose={close} title="Fitness profile" description="Used for BMI and calorie estimates.">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          const body: FitnessProfileIn = {
            height_cm: num(String(f.get("height_cm") ?? "")) === null ? null : String(f.get("height_cm")),
            activity_level: f.get("activity_level") as FitnessProfileIn["activity_level"],
            goal: f.get("goal") as FitnessProfileIn["goal"],
            dietary_preference: (String(f.get("diet")) || null) as Diet | null,
            allergies: list(f.get("allergies")),
            food_restrictions: list(f.get("restrictions")),
            medical_flags: flags as FitnessProfileIn["medical_flags"],
            health_data_consent: f.get("consent") === "on",
          };
          save.mutate(body, { onSuccess: close });
        }}
      >
        {save.error && <Alert tone="danger">{errorText(save.error)}</Alert>}
        <div className="grid gap-4 sm:grid-cols-2">
          <FormField label="Height (cm)" name="height_cm" type="number" step="0.1" min={100} max={250} defaultValue={p?.height_cm ? Number(p.height_cm) : undefined} />
          <Field label="Goal">
            {(id) => (
              <Select id={id} name="goal" defaultValue={p?.goal ?? "maintenance"}>
                {Object.entries(GOAL_LABEL).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Activity">
            {(id) => (
              <Select id={id} name="activity_level" defaultValue={p?.activity_level ?? "light"}>
                {Object.entries(ACTIVITY_LABEL).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Diet">
            {(id) => (
              <Select id={id} name="diet" defaultValue={p?.dietary_preference ?? ""}>
                <option value="">Not set</option>
                {Object.entries(DIET_LABEL).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <FormField label="Allergies" name="allergies" placeholder="peanuts, shellfish" defaultValue={p?.allergies.join(", ")} />
          <FormField label="Foods to avoid" name="restrictions" placeholder="onion, garlic" defaultValue={p?.food_restrictions.join(", ")} />
        </div>
        <fieldset className="space-y-2">
          <legend className="text-sm font-medium">Health conditions (optional)</legend>
          <p className="text-xs text-text-muted">Calorie targets aren&apos;t calculated automatically when any of these apply.</p>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            {MEDICAL_FLAGS.map((flag) => (
              <label key={flag} className="flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  className="size-4 accent-lime-strong"
                  checked={flags.includes(flag)}
                  onChange={() => setFlags((cur) => (cur.includes(flag) ? cur.filter((x) => x !== flag) : [...cur, flag]))}
                />
                {humanize(flag)}
              </label>
            ))}
          </div>
          {!hadConsent && (
            <label className="flex items-start gap-2 text-sm">
              <input type="checkbox" name="consent" className="mt-0.5 size-4 accent-lime-strong" />
              <span>
                {memberId ? "The member agrees" : "I agree"} to store health information for coaching
                <span className="block text-xs text-text-muted">Visible only to {memberId ? "them" : "you"}, assigned trainers and permitted staff.</span>
              </span>
            </label>
          )}
        </fieldset>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={close}>
            Cancel
          </Button>
          <Button type="submit" disabled={save.isPending}>
            Save profile
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

const METRIC_FIELDS = [
  ["weight_kg", "Weight (kg)", 20, 350],
  ["body_fat_pct", "Body fat %", 2, 70],
  ["waist_cm", "Waist (cm)", 30, 250],
  ["hip_cm", "Hip (cm)", 30, 250],
  ["chest_cm", "Chest (cm)", 30, 250],
  ["arm_cm", "Arm (cm)", 10, 100],
  ["thigh_cm", "Thigh (cm)", 20, 150],
] as const;

function MetricDialog({ open, onClose, memberId }: { open: boolean; onClose: () => void; memberId?: string }) {
  const add = useAddMetric(memberId);
  const close = () => {
    add.reset();
    onClose();
  };
  return (
    <Dialog open={open} onClose={close} title="Add measurement" description="Fill in what you measured; everything is optional except one value.">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          const body: Record<string, string | null> = { measured_on: String(f.get("measured_on") ?? "") || null, notes: String(f.get("notes") ?? "").trim() || null };
          for (const [k] of METRIC_FIELDS) body[k] = String(f.get(k) ?? "") || null;
          add.mutate(body, { onSuccess: close });
        }}
      >
        {add.error && <Alert tone="danger">{errorText(add.error)}</Alert>}
        <FormField label="Date" name="measured_on" type="date" />
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-3">
          {METRIC_FIELDS.map(([k, label, min, max]) => (
            <FormField key={k} label={label} name={k} type="number" step="0.1" min={min} max={max} />
          ))}
        </div>
        <FormField label="Note" name="notes" maxLength={300} />
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={close}>
            Cancel
          </Button>
          <Button type="submit" disabled={add.isPending}>
            <Ruler aria-hidden /> Save
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function TargetsDialog({ open, onClose, memberId }: { open: boolean; onClose: () => void; memberId: string }) {
  const calc = useCalculateTargets(memberId);
  const save = useSaveTargets(memberId);
  const [opts, setOpts] = useState({ deficit_pct: 15, surplus_pct: 10, protein_g_per_kg: 1.6, use_body_fat: true });
  const [manual, setManual] = useState(false);
  const close = () => {
    calc.reset();
    save.reset();
    onClose();
  };
  const usable = calc.data && !calc.data.blocked && !calc.data.missing?.length;
  return (
    <Dialog open={open} onClose={close} title="Nutrition targets" description="Calculated targets are estimates (Mifflin-St Jeor or Katch-McArdle). Review before saving." className="max-w-xl">
      <div className="space-y-4">
        {(save.error || calc.error) && <Alert tone="danger">{errorText(save.error ?? calc.error)}</Alert>}
        <div role="tablist" className="flex gap-2">
          <Button size="sm" variant={manual ? "ghost" : "secondary"} onClick={() => setManual(false)}>
            Calculate
          </Button>
          <Button size="sm" variant={manual ? "secondary" : "ghost"} onClick={() => setManual(true)}>
            Set manually
          </Button>
        </div>
        {!manual ? (
          <>
            <div className="grid grid-cols-3 gap-3">
              <FormField label="Deficit %" type="number" min={0} max={25} value={opts.deficit_pct} onChange={(e) => setOpts({ ...opts, deficit_pct: Number(e.target.value) })} />
              <FormField label="Surplus %" type="number" min={0} max={15} value={opts.surplus_pct} onChange={(e) => setOpts({ ...opts, surplus_pct: Number(e.target.value) })} />
              <FormField label="Protein g/kg" type="number" step="0.1" min={1} max={2.5} value={opts.protein_g_per_kg} onChange={(e) => setOpts({ ...opts, protein_g_per_kg: Number(e.target.value) })} />
            </div>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" className="size-4 accent-lime-strong" checked={opts.use_body_fat} onChange={(e) => setOpts({ ...opts, use_body_fat: e.target.checked })} />
              Use the latest body-fat % when available
            </label>
            <Button variant="secondary" disabled={calc.isPending} onClick={() => calc.mutate(opts)}>
              <Calculator aria-hidden /> Calculate
            </Button>
            {calc.data && <CalcSummary r={calc.data} />}
            <div className="flex justify-end gap-2">
              <Button variant="secondary" onClick={close}>
                Cancel
              </Button>
              <Button disabled={!usable || save.isPending} onClick={() => save.mutate({ from_calculation: opts }, { onSuccess: close })}>
                Save these targets
              </Button>
            </div>
          </>
        ) : (
          <form
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault();
              const f = new FormData(e.currentTarget);
              const n = (k: string) => (f.get(k) ? Number(f.get(k)) : null);
              save.mutate({ kcal: n("kcal"), protein_g: n("protein_g"), carbs_g: n("carbs_g"), fat_g: n("fat_g"), fiber_g: n("fiber_g"), note: String(f.get("note") ?? "").trim() || null }, { onSuccess: close });
            }}
          >
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
              <FormField label="kcal" name="kcal" type="number" min={800} max={6000} required />
              <FormField label="Protein g" name="protein_g" type="number" min={0} max={500} required />
              <FormField label="Carbs g" name="carbs_g" type="number" min={0} max={1000} required />
              <FormField label="Fat g" name="fat_g" type="number" min={0} max={400} required />
              <FormField label="Fiber g" name="fiber_g" type="number" min={0} max={100} />
            </div>
            <FormField label="Note for the member" name="note" maxLength={300} />
            <p className="text-xs text-text-muted">Protein × 4 + carbs × 4 + fat × 9 must be within 15% of the calories.</p>
            <div className="flex justify-end gap-2">
              <Button type="button" variant="secondary" onClick={close}>
                Cancel
              </Button>
              <Button type="submit" disabled={save.isPending}>
                Save targets
              </Button>
            </div>
          </form>
        )}
      </div>
    </Dialog>
  );
}
