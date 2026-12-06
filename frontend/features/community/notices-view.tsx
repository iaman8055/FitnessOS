"use client";

import { Bell, Pencil, Plus } from "lucide-react";
import { useState, type FormEvent } from "react";

import { PageHeader } from "@/components/data/data";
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
import { formatDateTime, humanize } from "@/lib/format";

import { communityError, useNotices, useSaveNotice, type Notice } from "./api";
import { CommunityTabs, LockedOr } from "./feed-view";

const CATEGORIES = ["general", "schedule", "holiday", "maintenance", "policy", "offer"] as const;

export function toLocalInput(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export const fromLocalInput = (v: FormDataEntryValue | null): string | null => (v && String(v) ? new Date(String(v)).toISOString() : null);

export function NoticesView() {
  const { me } = useAuth();
  const manager = me?.permissions.includes("community.manage") ?? false;
  const { data, error, isPending, refetch } = useNotices("gym");
  const [editing, setEditing] = useState<Notice | "new" | null>(null);
  const branches = useBranches();
  const branchName = (id: string) => branches.data?.find((b) => b.id === id)?.name ?? "Branch";

  return (
    <div className="space-y-5">
      <PageHeader
        title="Community"
        description="Notices appear at the top of the member app until they expire."
        actions={
          manager && (
            <Button onClick={() => setEditing("new")}>
              <Plus aria-hidden /> New notice
            </Button>
          )
        }
      />
      <CommunityTabs />
      {isPending ? (
        <Skeleton className="h-48" />
      ) : error ? (
        <LockedOr error={error} title="Couldn't load notices" onRetry={() => void refetch()} />
      ) : data.length === 0 ? (
        <EmptyState icon={Bell} title="No notices" description="Use notices for timetable changes, holidays, maintenance and policies." />
      ) : (
        <ul className="space-y-3">
          {data.map((n) => (
            <li key={n.id} className="rounded-lg border border-border bg-surface p-4">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0 space-y-1">
                  <p className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold">{n.title}</span>
                    {n.priority === "important" && <Badge tone="danger">Important</Badge>}
                    <Badge tone={n.live ? "success" : n.status === "draft" ? "warning" : "neutral"}>{n.live ? "Live" : n.status === "published" ? "Scheduled or expired" : humanize(n.status)}</Badge>
                    <Badge tone="neutral">{humanize(n.category)}</Badge>
                  </p>
                  <p className="text-xs text-text-muted">
                    From {formatDateTime(n.publish_at)}
                    {n.expires_at && ` until ${formatDateTime(n.expires_at)}`} · {n.branch_ids.length ? n.branch_ids.map(branchName).join(", ") : "All branches"} · read by {n.read_count ?? 0}
                  </p>
                  <p className="line-clamp-3 whitespace-pre-line text-sm">{n.body}</p>
                </div>
                {manager && (
                  <Button size="icon" variant="ghost" aria-label={`Edit ${n.title}`} onClick={() => setEditing(n)}>
                    <Pencil />
                  </Button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
      <NoticeDialog key={editing === "new" ? "new" : (editing?.id ?? "none")} notice={editing} onClose={() => setEditing(null)} />
    </div>
  );
}

function NoticeDialog({ notice, onClose }: { notice: Notice | "new" | null; onClose: () => void }) {
  const save = useSaveNotice();
  const branches = useBranches();
  const existing = notice && notice !== "new" ? notice : null;
  const [branchIds, setBranchIds] = useState<string[]>(existing?.branch_ids ?? []);
  const submit = (e: FormEvent<HTMLFormElement>, status?: "draft" | "published" | "archived") => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const common = {
      title: String(f.get("title") ?? "").trim(),
      body: String(f.get("body") ?? "").trim(),
      category: f.get("category") as (typeof CATEGORIES)[number],
      priority: f.get("priority") as "normal" | "important",
      branch_ids: branchIds,
      expires_at: fromLocalInput(f.get("expires_at")),
    };
    const publishAt = fromLocalInput(f.get("publish_at"));
    const intent = (e.nativeEvent as SubmitEvent).submitter?.getAttribute("value") ?? status;
    if (existing) {
      save.mutate(
        { id: existing.id, body: { ...common, ...(publishAt ? { publish_at: publishAt } : {}), ...(intent ? { status: intent as "draft" | "published" | "archived" } : {}) } },
        { onSuccess: onClose },
      );
    } else {
      save.mutate({ body: { ...common, publish_at: publishAt, publish: intent === "published" } }, { onSuccess: onClose });
    }
  };
  return (
    <Dialog open={notice !== null} onClose={onClose} title={existing ? "Edit notice" : "New notice"} className="max-w-xl">
      <form onSubmit={(e) => submit(e)} className="space-y-4">
        {save.error && <Alert tone="danger">{communityError(save.error)}</Alert>}
        <Field label="Title">{(id) => <Input id={id} name="title" required minLength={2} maxLength={120} defaultValue={existing?.title} />}</Field>
        <Field label="Message">{(id) => <Textarea id={id} name="body" required rows={5} maxLength={5000} defaultValue={existing?.body} />}</Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Category">
            {(id) => (
              <Select id={id} name="category" defaultValue={existing?.category ?? "general"}>
                {CATEGORIES.map((c) => (
                  <option key={c} value={c}>
                    {humanize(c)}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Priority">
            {(id) => (
              <Select id={id} name="priority" defaultValue={existing?.priority ?? "normal"}>
                <option value="normal">Normal</option>
                <option value="important">Important (shown first)</option>
              </Select>
            )}
          </Field>
          <Field label="Show from" hint="Leave empty to show now">
            {(id) => <Input id={id} name="publish_at" type="datetime-local" defaultValue={toLocalInput(existing?.publish_at)} />}
          </Field>
          <Field label="Hide after (optional)">{(id) => <Input id={id} name="expires_at" type="datetime-local" defaultValue={toLocalInput(existing?.expires_at)} />}</Field>
        </div>
        {(branches.data?.length ?? 0) > 1 && (
          <fieldset className="space-y-2 text-sm">
            <legend className="font-medium">Branches (none ticked = all)</legend>
            {branches.data?.map((b) => (
              <label key={b.id} className="flex items-center gap-2">
                <input
                  type="checkbox"
                  className="size-4 accent-lime-strong"
                  checked={branchIds.includes(b.id)}
                  onChange={(e) => setBranchIds((ids) => (e.target.checked ? [...ids, b.id] : ids.filter((i) => i !== b.id)))}
                />
                {b.name}
              </label>
            ))}
          </fieldset>
        )}
        <div className="flex flex-wrap justify-end gap-2">
          <Button type="button" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          {existing?.status === "published" ? (
            <>
              <Button type="submit" variant="secondary" value="archived" disabled={save.isPending}>
                Archive
              </Button>
              <Button type="submit" disabled={save.isPending}>
                Save
              </Button>
            </>
          ) : (
            <>
              <Button type="submit" variant="secondary" value="draft" disabled={save.isPending}>
                Save draft
              </Button>
              <Button type="submit" value="published" disabled={save.isPending}>
                Publish
              </Button>
            </>
          )}
        </div>
      </form>
    </Dialog>
  );
}
