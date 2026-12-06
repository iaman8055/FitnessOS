"use client";

import { Plus, Trophy } from "lucide-react";
import { useState, type FormEvent } from "react";

import { PageHeader, Table, Td, Th } from "@/components/data/data";
import { EmptyState } from "@/components/states/empty-state";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field, Select, Textarea } from "@/components/ui/controls";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useBranches } from "@/features/gym-settings/api";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatDate, humanize } from "@/lib/format";
import { cn } from "@/lib/utils";

import {
  communityError,
  PHASE_TONE,
  useAddScore,
  useCompetitionAction,
  useCompetitions,
  useLeaderboard,
  useParticipants,
  useSaveCompetition,
  useScores,
  useVoidScore,
  type Competition,
  type Leaderboard,
  type Scope,
} from "./api";
import { CommunityTabs, LockedOr } from "./feed-view";

const METRICS = [
  { value: "attendance_days", label: "Days at the gym (from check-ins)" },
  { value: "workout_sessions", label: "Workouts completed (from the app)" },
  { value: "manual", label: "Score entered by staff (e.g. deadlift, 5 km time)" },
] as const;

export const fmtScore = (v: number) => (Number.isInteger(v) ? String(v) : v.toFixed(2).replace(/0$/, ""));

export function CompetitionsView({ surface = "gym" }: { surface?: "gym" | "trainer" }) {
  const { me } = useAuth();
  const manager = me?.permissions.includes("community.manage") ?? false;
  const { data, error, isPending, refetch } = useCompetitions("gym");
  const [editing, setEditing] = useState<Competition | "new" | null>(null);
  const [viewing, setViewing] = useState<Competition | null>(null);

  return (
    <div className="space-y-5">
      <PageHeader
        title="Community"
        description="Challenges members join in the app. Leaderboards show first name and initial only, and members can opt out."
        actions={
          manager && (
            <Button onClick={() => setEditing("new")}>
              <Plus aria-hidden /> New competition
            </Button>
          )
        }
      />
      <CommunityTabs surface={surface} />
      {isPending ? (
        <Skeleton className="h-48" />
      ) : error ? (
        <LockedOr error={error} title="Couldn't load competitions" onRetry={() => void refetch()} />
      ) : data.length === 0 ? (
        <EmptyState icon={Trophy} title="No competitions" description="Attendance streaks, workout challenges or staff-scored lifts." />
      ) : (
        <ul className="grid gap-3 md:grid-cols-2">
          {data.map((c) => (
            <li key={c.id} className="space-y-2 rounded-lg border border-border bg-surface p-4">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <p className="font-semibold">{c.title}</p>
                  <p className="text-sm text-text-muted">
                    {c.metric_label}
                    {c.unit ? ` (${c.unit})` : ""} · {formatDate(c.starts_on)} – {formatDate(c.ends_on)}
                  </p>
                  <p className="text-xs text-text-muted">
                    {c.branch_name ?? "All branches"} · {c.participants} participant(s)
                  </p>
                </div>
                <Badge tone={PHASE_TONE[c.phase]}>{humanize(c.phase)}</Badge>
              </div>
              <div className="flex flex-wrap gap-2">
                <Button size="sm" variant="secondary" onClick={() => setViewing(c)}>
                  Leaderboard
                </Button>
                {manager && c.status !== "cancelled" && (
                  <Button size="sm" variant="ghost" onClick={() => setEditing(c)}>
                    Edit
                  </Button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
      <CompetitionDialog key={editing === "new" ? "new" : (editing?.id ?? "none")} competition={editing} onClose={() => setEditing(null)} />
      {viewing && <CompetitionDetail competition={viewing} manager={manager} onClose={() => setViewing(null)} />}
    </div>
  );
}

function CompetitionDialog({ competition, onClose }: { competition: Competition | "new" | null; onClose: () => void }) {
  const save = useSaveCompetition();
  const action = useCompetitionAction();
  const branches = useBranches();
  const existing = competition && competition !== "new" ? competition : null;
  const [metric, setMetric] = useState<string>(existing?.metric ?? "attendance_days");
  const [cancelling, setCancelling] = useState(false);

  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const common = {
      title: String(f.get("title") ?? "").trim(),
      description: String(f.get("description") ?? "").trim() || null,
      rules: String(f.get("rules") ?? "").trim() || null,
      branch_id: String(f.get("branch_id") ?? "") || null,
      unit: String(f.get("unit") ?? "").trim() || null,
      starts_on: String(f.get("starts_on")),
      ends_on: String(f.get("ends_on")),
    };
    if (existing) {
      save.mutate({ id: existing.id, body: common }, { onSuccess: onClose });
    } else {
      const publish = (e.nativeEvent as SubmitEvent).submitter?.getAttribute("value") === "publish";
      save.mutate(
        {
          body: {
            ...common,
            metric: metric as Competition["metric"],
            aggregation: (metric === "manual" ? f.get("aggregation") : "sum") as Competition["aggregation"],
            publish,
          },
        },
        { onSuccess: onClose },
      );
    }
  };
  const err = save.error ?? action.error;
  return (
    <Dialog open={competition !== null} onClose={onClose} title={existing ? "Edit competition" : "New competition"} className="max-w-xl">
      {cancelling && existing ? (
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            action.mutate({ id: existing.id, action: "cancel", reason: String(new FormData(e.currentTarget).get("reason") ?? "") }, { onSuccess: onClose });
          }}
        >
          {action.error && <Alert tone="danger">{communityError(action.error)}</Alert>}
          <Field label="Reason">{(id) => <Input id={id} name="reason" required minLength={3} maxLength={200} />}</Field>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={() => setCancelling(false)}>
              Back
            </Button>
            <Button type="submit" variant="destructive" disabled={action.isPending}>
              Cancel competition
            </Button>
          </div>
        </form>
      ) : (
        <form onSubmit={submit} className="space-y-4">
          {err && <Alert tone="danger">{communityError(err)}</Alert>}
          <Field label="Title">{(id) => <Input id={id} name="title" required minLength={2} maxLength={120} defaultValue={existing?.title} />}</Field>
          <Field label="How it's scored" hint={existing ? "Can't be changed after creating" : undefined}>
            {(id) => (
              <Select id={id} value={metric} disabled={Boolean(existing)} onChange={(e) => setMetric(e.target.value)}>
                {METRICS.map((m) => (
                  <option key={m.value} value={m.value}>
                    {m.label}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          {metric === "manual" && (
            <div className="grid gap-4 sm:grid-cols-2">
              {!existing && (
                <Field label="Combine entries by">
                  {(id) => (
                    <Select id={id} name="aggregation" defaultValue="max">
                      <option value="max">Best (highest)</option>
                      <option value="min">Best (lowest, e.g. times)</option>
                      <option value="sum">Total</option>
                    </Select>
                  )}
                </Field>
              )}
              <Field label="Unit">{(id) => <Input id={id} name="unit" maxLength={20} defaultValue={existing?.unit ?? ""} placeholder="kg, min, reps" />}</Field>
            </div>
          )}
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Starts on">{(id) => <Input id={id} name="starts_on" type="date" required defaultValue={existing?.starts_on} />}</Field>
            <Field label="Ends on">{(id) => <Input id={id} name="ends_on" type="date" required defaultValue={existing?.ends_on} />}</Field>
          </div>
          {(branches.data?.length ?? 0) > 1 && (
            <Field label="Branch">
              {(id) => (
                <Select id={id} name="branch_id" defaultValue={existing?.branch_id ?? ""}>
                  <option value="">All branches</option>
                  {branches.data?.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.name}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          )}
          <Field label="Description">{(id) => <Textarea id={id} name="description" rows={2} maxLength={5000} defaultValue={existing?.description ?? ""} />}</Field>
          <Field label="Rules">{(id) => <Textarea id={id} name="rules" rows={3} maxLength={5000} defaultValue={existing?.rules ?? ""} />}</Field>
          <div className="flex flex-wrap justify-end gap-2">
            {existing && (
              <Button type="button" variant="ghost" className="mr-auto text-danger" onClick={() => setCancelling(true)}>
                Cancel competition
              </Button>
            )}
            {existing?.status === "draft" && (
              <Button type="button" variant="secondary" disabled={action.isPending} onClick={() => action.mutate({ id: existing.id, action: "publish" }, { onSuccess: onClose })}>
                Publish
              </Button>
            )}
            {existing ? (
              <Button type="submit" disabled={save.isPending}>
                Save
              </Button>
            ) : (
              <>
                <Button type="submit" variant="secondary" value="draft" disabled={save.isPending}>
                  Save draft
                </Button>
                <Button type="submit" value="publish" disabled={save.isPending}>
                  Publish
                </Button>
              </>
            )}
          </div>
        </form>
      )}
    </Dialog>
  );
}

export function LeaderboardTable({ data }: { data: Leaderboard }) {
  return (
    <div className="space-y-2">
      {data.rows.length === 0 ? (
        <p className="text-sm text-text-muted">No scores yet.</p>
      ) : (
        <ol className="divide-y divide-border rounded-md border border-border">
          {data.rows.map((r, i) => (
            <li key={`${r.rank}-${r.name}-${i}`} className={cn("flex items-center gap-3 px-3 py-2 text-sm", r.is_me && "bg-accent/15 font-semibold")}>
              <span className={cn("tabular w-7 text-right font-bold", r.rank <= 3 ? "text-accent-text" : "text-text-muted")}>{r.rank}</span>
              <span className="flex-1">
                {r.name}
                {r.is_me && " (you)"}
              </span>
              <span className="tabular">
                {fmtScore(r.score)}
                {data.unit ? ` ${data.unit}` : ""}
              </span>
            </li>
          ))}
        </ol>
      )}
      <p className="text-xs text-text-muted">
        {data.note}
        {data.hidden_participants > 0 && ` ${data.hidden_participants} participant(s) chose not to appear.`}
        {data.lower_is_better && " Lower is better."}
      </p>
    </div>
  );
}

function CompetitionDetail({ competition: c, manager, onClose }: { competition: Competition; manager: boolean; onClose: () => void }) {
  const [tab, setTab] = useState<"board" | "people" | "scores">("board");
  const scope: Scope = "gym";
  const board = useLeaderboard(scope, c.id);
  return (
    <Dialog open onClose={onClose} title={c.title} description={`${c.metric_label} · ${formatDate(c.starts_on)} – ${formatDate(c.ends_on)}`} className="max-w-2xl">
      <div className="space-y-4">
        {manager && (
          <div role="tablist" className="flex gap-1 border-b border-border text-sm">
            {(
              [
                ["board", "Leaderboard"],
                ["people", "Participants"],
                ...(c.metric === "manual" ? [["scores", "Scores"]] : []),
              ] as [typeof tab, string][]
            ).map(([k, label]) => (
              <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)} className={cn("border-b-2 px-3 py-2 font-medium", tab === k ? "border-lime-strong" : "border-transparent text-text-muted")}>
                {label}
              </button>
            ))}
          </div>
        )}
        {tab === "board" && (board.data ? <LeaderboardTable data={board.data} /> : board.error ? <Alert tone="danger">{communityError(board.error)}</Alert> : <Skeleton className="h-32" />)}
        {tab === "people" && <Participants id={c.id} unit={c.unit} />}
        {tab === "scores" && <Scores competition={c} />}
      </div>
    </Dialog>
  );
}

function Participants({ id, unit }: { id: string; unit: string | null }) {
  const { data, isPending } = useParticipants(id);
  if (isPending) return <Skeleton className="h-32" />;
  if (!data?.length) return <p className="text-sm text-text-muted">Nobody has joined yet.</p>;
  return (
    <Table>
      <thead>
        <tr>
          <Th>Member</Th>
          <Th className="text-right">Score</Th>
          <Th>Leaderboard</Th>
        </tr>
      </thead>
      <tbody>
        {data.map((p) => (
          <tr key={p.member_id} className={cn(p.withdrawn_at && "opacity-60")}>
            <Td>
              {p.member_name}
              <span className="block text-xs text-text-muted">
                {p.member_code}
                {p.withdrawn_at && " · left"}
              </span>
            </Td>
            <Td className="tabular text-right">{p.score === null ? "—" : `${fmtScore(p.score)}${unit ? ` ${unit}` : ""}`}</Td>
            <Td>{p.in_leaderboard ? <Badge tone="success">Shown</Badge> : <Badge tone="neutral">Opted out</Badge>}</Td>
          </tr>
        ))}
      </tbody>
    </Table>
  );
}

function Scores({ competition: c }: { competition: Competition }) {
  const scores = useScores(c.id);
  const people = useParticipants(c.id);
  const add = useAddScore();
  const voidScore = useVoidScore();
  const [key, setKey] = useState(0);
  const active = (people.data ?? []).filter((p) => !p.withdrawn_at);
  return (
    <div className="space-y-4">
      {c.status === "published" && (
        <form
          key={key}
          className="grid gap-3 rounded-md border border-border p-3 sm:grid-cols-[1fr_120px_150px_auto] sm:items-end"
          onSubmit={(e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            add.mutate(
              { id: c.id, body: { member_id: String(f.get("member_id")), value: Number(f.get("value")), recorded_on: String(f.get("recorded_on")), note: String(f.get("note") ?? "").trim() || null } },
              { onSuccess: () => setKey((k) => k + 1) },
            );
          }}
        >
          {add.error && <Alert tone="danger" className="sm:col-span-4">{communityError(add.error)}</Alert>}
          <Field label="Member">
            {(id) => (
              <Select id={id} name="member_id" required defaultValue="">
                <option value="" disabled>
                  Choose…
                </option>
                {active.map((p) => (
                  <option key={p.member_id} value={p.member_id}>
                    {p.member_name}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label={`Value${c.unit ? ` (${c.unit})` : ""}`}>{(id) => <Input id={id} name="value" type="number" step="0.01" required />}</Field>
          <Field label="Date">{(id) => <Input id={id} name="recorded_on" type="date" required min={c.starts_on} max={c.ends_on} />}</Field>
          <Button type="submit" disabled={add.isPending}>
            Add
          </Button>
        </form>
      )}
      {scores.isPending ? (
        <Skeleton className="h-24" />
      ) : !scores.data?.length ? (
        <p className="text-sm text-text-muted">No scores entered.</p>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Member</Th>
              <Th className="text-right">Value</Th>
              <Th>Date</Th>
              <Th />
            </tr>
          </thead>
          <tbody>
            {scores.data.map((s) => (
              <tr key={s.id} className={cn(s.voided_at && "line-through opacity-60")}>
                <Td>{s.member_name}</Td>
                <Td className="tabular text-right">{fmtScore(s.value)}</Td>
                <Td>{formatDate(s.recorded_on)}</Td>
                <Td className="text-right">
                  {!s.voided_at && (
                    <Button size="sm" variant="ghost" disabled={voidScore.isPending} onClick={() => voidScore.mutate({ id: c.id, entryId: s.id })}>
                      Void
                    </Button>
                  )}
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
      <p className="text-xs text-text-muted">Entries are voided rather than edited, and every change is in the activity log.</p>
    </div>
  );
}
