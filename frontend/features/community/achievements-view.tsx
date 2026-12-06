"use client";

import { Award, Flag, Plus } from "lucide-react";
import { useState, type FormEvent } from "react";

import { PageHeader, Table, Td, Th } from "@/components/data/data";
import { EmptyState } from "@/components/states/empty-state";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, Select, Textarea } from "@/components/ui/controls";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { MemberSearch, type PickedMember } from "@/features/attendance/member-search";
import { isoToday } from "@/features/attendance/api";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatDate, formatRelative, humanize } from "@/lib/format";

import {
  ACHIEVEMENT_STATE,
  communityError,
  useAchievements,
  useCreateAchievement,
  useReports,
  useResolveReport,
  useReviewAchievement,
  useWall,
  type WallEntry,
} from "./api";
import { CommunityTabs, LockedOr } from "./feed-view";

export const CATEGORIES = ["milestone", "attendance", "transformation", "competition", "other"] as const;

export function WallGrid({ items }: { items: WallEntry[] }) {
  return (
    <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
      {items.map((w) => (
        <li key={w.id} className="space-y-1 rounded-lg border border-border bg-surface p-4">
          <p className="flex items-center gap-2 text-xs text-text-muted">
            <Award aria-hidden className="size-4 text-accent-text" /> {humanize(w.category)} · {formatDate(w.achieved_on)}
          </p>
          <p className="font-semibold">{w.title}</p>
          <p className="text-sm">{w.name}</p>
          {w.description && <p className="text-sm text-text-muted">{w.description}</p>}
        </li>
      ))}
    </ul>
  );
}

export function AchievementsView() {
  const { me } = useAuth();
  const manager = me?.permissions.includes("community.manage") ?? false;
  const pending = useAchievements("awaiting_approval", undefined, manager);
  const all = useAchievements(undefined, undefined, manager);
  const wall = useWall("gym");
  const review = useReviewAchievement();
  const [creating, setCreating] = useState(false);

  return (
    <div className="space-y-5">
      <PageHeader
        title="Community"
        description="Achievements appear on the Wall of Fame only after staff approve them and the member agrees."
        actions={
          manager && (
            <Button onClick={() => setCreating(true)}>
              <Plus aria-hidden /> Add achievement
            </Button>
          )
        }
      />
      <CommunityTabs />
      {review.error && <Alert tone="danger">{communityError(review.error)}</Alert>}

      {manager && (pending.data?.length ?? 0) > 0 && (
        <Card>
          <CardHeader>
            <CardTitle>Waiting for your approval</CardTitle>
            <CardDescription>Submitted by members, who have already agreed to show them.</CardDescription>
          </CardHeader>
          <CardContent>
            <ul className="divide-y divide-border">
              {pending.data?.map((a) => (
                <li key={a.id} className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between">
                  <div>
                    <p className="font-medium">{a.title}</p>
                    <p className="text-xs text-text-muted">
                      {a.member_name} · {formatDate(a.achieved_on)} · {humanize(a.category)}
                    </p>
                    {a.description && <p className="text-sm">{a.description}</p>}
                  </div>
                  <div className="flex gap-2">
                    <Button size="sm" disabled={review.isPending} onClick={() => review.mutate({ id: a.id, approve: true })}>
                      Approve
                    </Button>
                    <Button size="sm" variant="secondary" disabled={review.isPending} onClick={() => review.mutate({ id: a.id, approve: false, note: "Not approved" })}>
                      Decline
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}

      <section className="space-y-3">
        <h2 className="text-lg font-semibold">Wall of Fame</h2>
        {wall.isPending ? (
          <Skeleton className="h-32" />
        ) : wall.error ? (
          <LockedOr error={wall.error} title="Couldn't load the Wall of Fame" onRetry={() => void wall.refetch()} />
        ) : wall.data.length === 0 ? (
          <EmptyState icon={Award} title="The wall is empty" description="Add an achievement for a member; it appears once they agree." />
        ) : (
          <WallGrid items={wall.data} />
        )}
      </section>

      {manager && all.data && all.data.length > 0 && (
        <section className="space-y-3">
          <h2 className="text-lg font-semibold">All achievements</h2>
          <Table>
            <thead>
              <tr>
                <Th>Achievement</Th>
                <Th>Member</Th>
                <Th>Status</Th>
                <Th />
              </tr>
            </thead>
            <tbody>
              {all.data.map((a) => (
                <tr key={a.id}>
                  <Td>
                    {a.title}
                    <span className="block text-xs text-text-muted">{formatDate(a.achieved_on)}</span>
                  </Td>
                  <Td>{a.member_name}</Td>
                  <Td>
                    <Badge tone={ACHIEVEMENT_STATE[a.state].tone}>{ACHIEVEMENT_STATE[a.state].label}</Badge>
                  </Td>
                  <Td className="text-right">
                    {(a.state === "public" || a.state === "awaiting_consent") && (
                      <Button size="sm" variant="ghost" disabled={review.isPending} onClick={() => review.mutate({ id: a.id, approve: false, remove: true })}>
                        Remove
                      </Button>
                    )}
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </section>
      )}
      <CreateAchievementDialog open={creating} onClose={() => setCreating(false)} />
    </div>
  );
}

function CreateAchievementDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const create = useCreateAchievement();
  const [member, setMember] = useState<PickedMember | null>(null);
  const close = () => {
    create.reset();
    setMember(null);
    onClose();
  };
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!member) return;
    const f = new FormData(e.currentTarget);
    create.mutate(
      {
        member_id: member.id,
        title: String(f.get("title") ?? "").trim(),
        description: String(f.get("description") ?? "").trim() || null,
        category: f.get("category") as (typeof CATEGORIES)[number],
        achieved_on: String(f.get("achieved_on")),
      },
      { onSuccess: close },
    );
  };
  return (
    <Dialog open={open} onClose={close} title="Add an achievement" description="The member is asked in their app before it's shown to anyone.">
      <form onSubmit={submit} className="space-y-4">
        {create.error && <Alert tone="danger">{communityError(create.error)}</Alert>}
        <MemberSearch value={member} onChange={setMember} autoFocus />
        <Field label="Achievement">{(id) => <Input id={id} name="title" required minLength={2} maxLength={120} placeholder="100 workouts completed" />}</Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Category">
            {(id) => (
              <Select id={id} name="category" defaultValue="milestone">
                {CATEGORIES.map((c) => (
                  <option key={c} value={c}>
                    {humanize(c)}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Date">{(id) => <Input id={id} name="achieved_on" type="date" required max={isoToday()} defaultValue={isoToday()} />}</Field>
        </div>
        <Field label="Details (optional)" hint="Avoid body measurements or health details unless the member asked for them.">
          {(id) => <Textarea id={id} name="description" rows={2} maxLength={1000} />}
        </Field>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={close}>
            Cancel
          </Button>
          <Button type="submit" disabled={!member || create.isPending}>
            Add
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

export function ModerationView() {
  const { data, error, isPending, refetch } = useReports();
  const resolve = useResolveReport();
  return (
    <div className="space-y-5">
      <PageHeader title="Community" description="Posts and comments members reported. Hide them or keep them; either way the report is closed." />
      <CommunityTabs />
      {resolve.error && <Alert tone="danger">{communityError(resolve.error)}</Alert>}
      {isPending ? (
        <Skeleton className="h-40" />
      ) : error ? (
        <LockedOr error={error} title="Couldn't load reports" onRetry={() => void refetch()} />
      ) : data.length === 0 ? (
        <EmptyState icon={Flag} title="No open reports" description="When a member reports a post or comment, it shows up here." />
      ) : (
        <ul className="space-y-3">
          {data.map((r) => (
            <li key={`${r.target_type}-${r.target_id}`} className="space-y-2 rounded-lg border border-border bg-surface p-4">
              <p className="flex flex-wrap items-center gap-2 text-xs text-text-muted">
                <Badge tone="warning">{r.reports} report(s)</Badge>
                {humanize(r.target_type)} · first reported {formatRelative(r.created_at)} · currently {r.target_status}
              </p>
              <blockquote className="border-l-2 border-border pl-3 text-sm">{r.excerpt || "(empty)"}</blockquote>
              <p className="text-sm">
                <span className="text-text-muted">Reason: </span>
                {r.reason}
              </p>
              <div className="flex gap-2">
                <Button size="sm" variant="destructive" disabled={resolve.isPending} onClick={() => resolve.mutate({ target_type: r.target_type, target_id: r.target_id, outcome: "hidden" })}>
                  Hide it
                </Button>
                <Button size="sm" variant="secondary" disabled={resolve.isPending} onClick={() => resolve.mutate({ target_type: r.target_type, target_id: r.target_id, outcome: "kept" })}>
                  Keep it
                </Button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
